# 世界怎么看 MVP 开发版
1. 新建 Supabase 项目，在 SQL Editor 执行 schema.sql 一次。开启 Auth 匿名登录及邮箱登录，配置邮件验证和站点URL；公开运营前配置 CAPTCHA、限流和隐私政策。
2. 新建独立 GitHub 仓库，上传全部文件（包括隐藏的 .github）。Streamlit Cloud 选择 app.py，Secrets 填写：
```toml
[supabase]
url = "https://YOUR_PROJECT.supabase.co"
anon_key = "YOUR_ANON_KEY"
```
3. Windows 本地在项目目录运行 `python -m pip install -r requirements.txt`，然后 `python markets.py` 生成 candidates.csv。该文件为未审核海外市场候选，不能直接公开展示。人工结合国内热点筛选10题，避免政治、军事、博彩内容及重复主题。核对原文规则、事件状态、截止时间。Supabase Table Editor 的 topics 表填真实市场 id、中文 title、category、唯一 theme、中文 rules、deadline，审核后 published=true。关闭或已发生事件不得发布。
4. GitHub Settings → Secrets and variables → Actions 添加 SUPABASE_URL 和 SUPABASE_SERVICE_KEY（仅后台使用，严禁放到网页 Secrets 或代码）。Actions 手动运行 Daily market sync，随后每天北京时间8点计划更新（可能延迟）。
5. 管理员在 Table Editor 核实最终结果后填写 result=yes/no/void。用户成绩及结果页自动显示。提前关闭的市场须及时人工停止投票（将 deadline 改为当前时间）。
6. 当前是开发版：未联网验证 API、未填真实10题、未部署；热点匹配、审核界面、自动结算、主动邮件通知、游客跨会话持久化及防刷尚未实现。注册绑定流程需实际测试。匿名用户重新打开页面可能获得新身份。生产上线前验证数据授权、国内访问、备案、隐私及内容合规。
