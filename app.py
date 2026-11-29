import logging
from datetime import datetime, timezone, timedelta
import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title='世界怎么看', page_icon='🌏')
st.title('世界怎么看')
st.caption('先留下自己的判断，再看市场怎么想。无资金交易。')
log = logging.getLogger(__name__)
CHOICE = {'yes':'会','no':'不会','unsure':'暂不判断','void':'取消'}

def error_message(exc):
    code = getattr(exc, 'code', '')
    return {'same_password':'新密码不能与旧密码相同。', 'email_exists':'邮箱已注册，请直接登录。', 'user_already_exists':'邮箱已注册，请直接登录。', 'email_not_confirmed':'请先完成邮箱验证。', 'invalid_credentials':'邮箱或密码不正确。', 'over_email_send_rate_limit':'邮件发送过于频繁，请稍后再试。', 'weak_password':'密码强度不足，请更换密码。'}.get(code, '操作失败，请稍后重试或联系管理员。')

def report(exc):
    log.warning('Auth operation failed: %s', getattr(exc, 'code', type(exc).__name__))
    st.error(error_message(exc))

def dt(value):
    return datetime.fromisoformat(value.replace('Z','+00:00'))

def local(value):
    return dt(value).astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')

if 'client' not in st.session_state:
    try:
        c = st.secrets['supabase']
        st.session_state.client = create_client(c['url'], c['anon_key'])
    except Exception:
        st.error('数据库配置错误，请检查 Streamlit Secrets。'); st.stop()
s = st.session_state.client
if 'initialized' not in st.session_state:
    st.session_state.initialized = True
    try: s.auth.sign_in_anonymously()
    except Exception: st.warning('游客登录不可用，请使用邮箱登录。')
try:
    session = s.auth.get_session()
    user = s.auth.get_user().user if session else None
except Exception:
    st.error('暂时无法确认登录状态，请刷新后重试。'); st.stop()
uid = user.id if user else None
anonymous = bool(user and getattr(user,'is_anonymous',False))
email_now = getattr(user,'email',None) if user else None
# Pending email changes are not treated as confirmed accounts.
pending = st.session_state.get('pending_email')
if user and not anonymous and email_now and getattr(user,'email_confirmed_at',None):
    pending = None
    st.session_state.pop('pending_email',None)
registered = bool(user and not anonymous and email_now and getattr(user,'email_confirmed_at',None))
with st.sidebar:
    st.header('我的账号')
    if registered:
        st.success('已登录')
        st.write(email_now)
        st.caption('请在「我的成绩」查看预测记录。')
    elif pending or (user and not anonymous and email_now):
        st.info('等待邮箱验证。请打开验证邮件，完成后使用邮箱登录。')
        st.caption(pending or email_now)
    else:
        st.caption('游客模式 · 注册后可保存个人记录' if anonymous else '请登录或注册')
    if not registered:
        with st.form('login_form', clear_on_submit=True):
            email = st.text_input('邮箱').strip()
            pw = st.text_input('密码',type='password')
            login = st.form_submit_button('登录已有账号')
            signup = st.form_submit_button('注册 / 绑定游客记录',disabled=bool(pending or (user and not anonymous)))
        if login:
            try:
                s.auth.sign_in_with_password({'email':email,'password':pw})
                st.session_state.pop('pending_email',None); st.rerun()
            except Exception as exc: report(exc)
        if signup:
            if '@' not in email or len(pw)<6:
                st.error('请输入有效邮箱及至少6位密码。')
            else:
                try:
                    if anonymous:
                        # Update the existing anonymous identity, preserving its UID.
                        s.auth.update_user({'email':email,'password':pw})
                    elif user is None:
                        s.auth.sign_up({'email':email,'password':pw})
                    else:
                        st.error('当前账号不能重复注册。'); st.stop()
                    st.session_state.pending_email=email; st.rerun()
                except Exception as exc: report(exc)
    if user and st.button('退出登录' if registered else '退出当前身份'):
        try:
            s.auth.sign_out()
            st.session_state.pop('client',None)
            st.session_state.pop('pending_email',None)
            st.session_state.pop('initialized',None)
            st.rerun()
        except Exception as exc: report(exc)
try:
    topics=s.table('topics').select('*').eq('published',True).order('deadline').order('id').execute().data
    votes=s.table('votes').select('*').eq('user_id',uid).execute().data if uid else []
except Exception:
    st.error('数据库读取失败，请检查配置及SQL。'); st.stop()
vm={v['topic_id']:v for v in votes}
now=datetime.now(timezone.utc)
active=[t for t in topics if not t['result'] and dt(t['deadline'])>now]
a,b,c=st.tabs(['今日预测','结果揭晓','我的成绩'])
with a:
    st.caption(f'当前 {len(active)} 个有效话题')
    if not active: st.info('等待管理员发布新话题。')
    for t in active[:10]:
        with st.container(border=True):
            st.caption(t['category']); st.subheader(t['title']); st.caption('截止：'+local(t['deadline'])+'（北京时间）')
            with st.expander('结果判定规则'): st.write(t['rules'])
            if t['id'] not in vm:
                for col,(label,val) in zip(st.columns(3),[('会','yes'),('不会','no'),('暂不判断','unsure')]):
                    if col.button(label,key=t['id']+val,disabled=not uid):
                        try: s.table('votes').insert({'topic_id':t['id'],'user_id':uid,'choice':val}).execute(); st.rerun()
                        except Exception: st.error('投票未保存，请刷新重试。')
                st.caption('投票后揭晓')
            else:
                st.caption('你的判断：'+CHOICE[vm[t['id']]['choice']])
                try: r=s.rpc('reveal',{'p_id':t['id']}).execute().data
                except Exception: st.warning('结果暂时无法读取，请稍后重试。'); continue
                h=r['history']; n=r['yes']+r['no']; x,y=st.columns(2)
                x.metric('海外市场概率',f"{h[-1]['probability']:.0%}" if h and h[-1]['probability'] is not None else '暂无')
                y.metric('本站看好比例',f"{r['yes']/n:.0%}" if n else '暂无')
                st.caption(f'有效判断 {n} 人；暂不判断 {r["unsure"]} 人。本站投票比例不代表总体民意。')
                if h:
                    st.caption('数据日期：'+h[-1]['day'])
                    df=pd.DataFrame(h).dropna(subset=['probability'])
                    if len(df)>=2:
                        df['概率 (%)']=df['probability'].astype(float)*100
                        df['日期']=pd.to_datetime(df['day'])
                        st.line_chart(df.set_index('日期')['概率 (%)'])
                    else: st.caption('历史数据不足两天，暂不绘制趋势图。')
with b:
    resolved=[t for t in topics if t['result']]
    if not resolved: st.info('暂无已揭晓话题。')
    for t in resolved:
        with st.container(border=True):
            st.write(t['title']); st.write('最终结果：'+CHOICE[t['result']])
with c:
    if not registered: st.info('游客记录可能随浏览器会话结束而丢失，建议注册绑定当前身份。登录其他已有账号不会自动合并游客记录。')
    mine=[(t,vm[t['id']]) for t in topics if t['id'] in vm]
    scored=[(t,v) for t,v in mine if t['result'] in ('yes','no') and v['choice'] in ('yes','no')]
    correct=sum(t['result']==v['choice'] for t,v in scored)
    waiting=sum(not t['result'] for t,v in mine)
    x,y=st.columns(2); x.metric('累计参与',len(votes)); y.metric('待揭晓',waiting)
    x,y=st.columns(2); x.metric('正确次数',correct); y.metric('正确率',f'{correct/len(scored):.0%}' if scored else '暂无')
    st.caption(f'已计分 {len(scored)} 题；取消及暂不判断不计入正确率。仅统计可见话题的结果。')
    if not mine: st.info('还没有预测记录，先参与一个话题吧。')
    for t,v in mine:
        with st.container(border=True):
            st.write(t['title']); st.caption('你的判断：'+CHOICE[v['choice']])
            if not t['result']: st.write('待揭晓')
            else:
                st.write('最终结果：'+CHOICE[t['result']])
                st.write('不计分' if t['result']=='void' or v['choice']=='unsure' else '正确' if t['result']==v['choice'] else '错误')
