from pathlib import Path
import logging
from datetime import datetime, timezone, timedelta
import pandas as pd
import streamlit as st
from supabase import create_client

st.set_page_config(page_title='世界怎么看', page_icon='🌏', layout='centered', initial_sidebar_state='collapsed')
st.markdown("""<style>
.block-container {max-width: 780px; padding-top: 2.5rem; padding-bottom: 3rem;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 16px;}
[data-testid="stMetricValue"] {font-size: 1.8rem;}
.stButton button {min-height: 44px; border-radius: 10px;}
.stTabs [data-baseweb="tab"] {font-weight: 600;}
@media(max-width: 600px) {
.block-container {padding: 2.5rem 1rem 2rem;}
[data-testid="stMetricValue"] {font-size: 1.5rem;}
h2 {font-size: 1.25rem !important;}
}
</style>""", unsafe_allow_html=True)
st.title('世界怎么看')
st.caption('预见未来，验证你的判断。')
st.caption('独立判断 · 观察市场 · 等待结果 | 无资金交易')
with st.container(border=True):
    st.markdown('**关于数据来源 · Polymarket**')
    st.caption('Polymarket 是国际预测市场平台，涵盖经济、科技、商业、体育等未来事件，其市场价格反映参与者的集体预期。本站每日同步其公开市场数据，供读者独立判断和比较。')
    st.caption('每日北京时间08:00计划同步 · 本站与 Polymarket 无官方隶属关系。')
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
with st.expander('我的账号 · 已登录' if registered else '我的账号 · 登录 / 注册'):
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
    topics=s.table('topics').select('*').order('deadline').order('id').execute().data
    votes=s.table('votes').select('*').eq('user_id',uid).execute().data if uid else []
except Exception:
    st.error('数据库读取失败，请检查配置及SQL。'); st.stop()
vm={v['topic_id']:v for v in votes}
now=datetime.now(timezone.utc)
active=[t for t in topics if t['published'] and not t['result'] and dt(t['deadline'])>now]
is_admin=False
if registered:
    try: is_admin=bool(s.rpc('is_admin').execute().data)
    except Exception: pass
if is_admin and st.sidebar.checkbox('进入运营后台'):
    from admin_panel import panel
    panel(s)
    st.stop()
a,b,c,d=st.tabs(['今日预测','结果揭晓','我的成绩','排行榜'])
with a:
    done = sum(t['id'] in vm for t in active)
    st.markdown('### 今天，你怎么看？')
    st.caption(f'{now.astimezone(timezone(timedelta(hours=8))):%Y年%m月%d日} · 北京时间')
    st.progress(done / len(active) if active else 0)
    st.caption(f'已参与 {done} / {len(active)} 个有效话题')
    categories = sorted({t['category'] for t in active if t.get('category')})
    category = st.selectbox('话题分类', ['全部'] + categories)
    only_new = st.checkbox('只看未参与的话题')
    visible = [t for t in active if (category == '全部' or t.get('category') == category) and (not only_new or t['id'] not in vm)]
    if active and not visible: st.info('当前筛选条件下没有话题。')
    if not active: st.info('等待管理员发布新话题。')
    for t in visible:
        with st.container(border=True):
            remaining = (dt(t['deadline']) - now).total_seconds()
            countdown = f'剩余约 {int(remaining // 86400)} 天' if remaining >= 86400 else '不足24小时'
            st.caption(f"{t['category']}  ·  {countdown}")
            cover = Path(__file__).resolve().parent / 'images' / (str(t['id']) + '.webp')
            if t.get('cover_url'):
                st.image(t['cover_url'], use_container_width=True)
                st.caption('AI生成示意图，不代表预测结果')
            elif cover.is_file():
                st.image(str(cover), use_container_width=True)
                st.caption('AI生成示意图，不代表预测结果')
            st.subheader(t['title'])
            st.caption('截止：'+local(t['deadline'])+'（北京时间）')
            if t.get('description'): st.write(t['description'])
            elif t.get('theme'): st.caption('关注焦点：'+str(t['theme']))
            with st.expander('结果判定规则'): st.write(t['rules'])
            if t['id'] not in vm:
                for col,(label,val) in zip([*st.columns(2),st],[('会','yes'),('不会','no'),('暂不判断','unsure')]):
                    if col.button(label,key=t['id']+val,disabled=not uid,use_container_width=True):
                        try: s.table('votes').insert({'topic_id':t['id'],'user_id':uid,'choice':val}).execute(); st.rerun()
                        except Exception: st.error('投票未保存，请刷新重试。')
                st.caption('先做出独立判断，再解锁海外市场概率与本站观点。注册用户在结算时预测正确可获10积分。')
            else:
                st.success('已记录 · 你的判断：'+CHOICE[vm[t['id']]['choice']])
                try: r=s.rpc('reveal',{'p_id':t['id']}).execute().data
                except Exception: st.warning('结果暂时无法读取，请稍后重试。'); continue
                h=sorted(r['history'] or [], key=lambda row: row['day']); n=r['yes']+r['no']; x,y=st.columns(2)
                delta = None
                if len(h)>=2 and h[-1]['probability'] is not None and h[-2]['probability'] is not None:
                    delta = f"{(float(h[-1]['probability'])-float(h[-2]['probability']))*100:+.1f} 个百分点"
                x.metric('海外市场概率',f"{float(h[-1]['probability']):.1%}" if h and h[-1]['probability'] is not None else '暂无',delta=delta)
                y.metric('本站赞同比例',f"{r['yes']/n:.0%}" if n else '暂无')
                st.caption(f'有效判断 {n} 人；暂不判断 {r["unsure"]} 人。本站投票比例不代表总体民意。')
                if h:
                    st.caption('海外概率来源：Polymarket · 数据日期：'+h[-1]['day'])
                    if (datetime.now(timezone(timedelta(hours=8))).date()-datetime.fromisoformat(h[-1]['day']).date()).days>2:
                        st.warning('数据可能延迟，请留意最后更新日期。')
                    df=pd.DataFrame(h).dropna(subset=['probability'])
                    if len(df)>=2:
                        df['概率 (%)']=df['probability'].astype(float)*100
                        df['日期']=pd.to_datetime(df['day'])
                        import altair as alt
                        chart = alt.Chart(df).mark_line(point=True).encode(
                            x=alt.X('日期:T', title=None, axis=alt.Axis(format='%m/%d')),
                            y=alt.Y('概率 (%):Q', scale=alt.Scale(domain=[0,100]), title='概率 (%)'),
                            tooltip=[alt.Tooltip('日期:T',format='%Y-%m-%d'),alt.Tooltip('概率 (%):Q',format='.1f')]
                        ).properties(height=180)
                        st.altair_chart(chart,use_container_width=True)
                    else: st.caption('历史数据不足两天，暂不绘制趋势图。')
with b:
    resolved=[t for t in topics if t['published'] and t['result']]
    if not resolved: st.info('暂无已揭晓话题。')
    for t in resolved:
        with st.container(border=True):
            st.write(t['title']); st.write('最终结果：'+CHOICE[t['result']])
            if t.get('resolution_note'): st.write(t['resolution_note'])
with c:
    awards=[]
    points_ok=False
    if registered:
        try:
            offset=0
            while True:
                batch=s.table('prediction_points').select('topic_id,points,awarded_at').order('awarded_at',desc=True).order('topic_id').range(offset,offset+499).execute().data
                awards.extend(batch)
                if len(batch)<500: break
                offset+=500
            points_ok=True
        except Exception: st.warning('积分暂不可用，请检查 V1.4 数据库升级。')
    if points_ok:
        total=sum(x['points'] for x in awards)
        levels=[(0,'未来观察者'),(100,'预测达人'),(500,'趋势洞察者'),(1000,'资深预测家'),(3000,'未来智者'),(10000,'预测大师')]
        idx=max(i for i,(threshold,_) in enumerate(levels) if total>=threshold)
        st.metric('累计预测积分',total)
        st.write(f'Lv.{idx+1} · {levels[idx][1]}')
        if idx+1<len(levels):
            lo,hi=levels[idx][0],levels[idx+1][0]
            st.progress((total-lo)/(hi-lo)); st.caption(f'距离下一级还需 {hi-total} 分')
        st.caption('积分仅用于荣誉展示，不可兑换、转让或提现。')
        with st.expander('积分明细'):
            titles={t['id']:t['title'] for t in topics}
            if not awards: st.caption('暂无积分记录')
            for award in awards:
                st.write(titles.get(award['topic_id'],'历史话题')+' · +10')
                st.caption(local(award['awarded_at']))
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

with d:
    st.subheader('预测达人排行榜')
    st.caption('按结算获得的荣誉积分排序；仅展示匿名代号。')
    period=st.radio('榜单',['本月榜','历史总榜'],horizontal=True)
    if not uid: st.info('请登录后查看。')
    else:
        try:
            leaders=s.rpc('prediction_leaderboard',{'p_month':period=='本月榜'}).execute().data
            if not leaders: st.info('暂无已获得积分的用户。')
            for i,row in enumerate(leaders,1):
                x,y=st.columns([3,1]); x.write(f"{i}. {row['alias']}"); y.write(f"{row['total']} 分")
        except Exception: st.warning('排行榜暂不可用，请检查 V1.4 数据库升级。')
