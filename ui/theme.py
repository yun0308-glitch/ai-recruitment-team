"""視覺設計（platform 版）：只改外觀，不改任何功能或文字。

載入順序在 components.CSS／APP_CSS 之後，以覆寫方式套用：
- 單一主色藍（AI 產出、目前步驟、需要你決定的區塊）
- 琥珀色＝值得留意（原本的橘色 man 標籤）；綠＝完成／錄用；玫瑰紅＝疑慮／不錄用
- 淺灰底＋白色大圓角卡片、頂部列、可收合的窄側欄、滑過與進場動態
"""
from __future__ import annotations

import html

FONTS = (
    "https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700"
    "&family=Mulish:wght@600;700;800&family=Noto+Sans+TC:wght@400;500;600;700"
    "&family=Spline+Sans+Mono:wght@400;500;600&display=swap"
)

THEME_CSS = """
:root{--ai:#2563eb;--ai-bg:#e0e7ff;--ai-ink:#1e3a8a;--man:#b45309;--man-bg:#fdecc8;--ok:#047857;--ok-bg:#d1fae5;
 --bad:#be123c;--bad-bg:#ffe4e6;--ink:#0f172a;--mute:#475569;--line:#e4e4e7;--edge:#d4d4d8;--soft:#f0f0f2;--canvas:#f8f8f9;
 --head:'Mulish','Noto Sans TC',sans-serif;--mono:'Spline Sans Mono','SF Mono',Menlo,monospace}
.ui{color:var(--ink)}
.ui h3,.ui h4{font-family:var(--head)}
/* 標籤 */
.tag{border-radius:6px;font-size:12.5px;font-weight:500;padding:2px 9px}

.tag.ai{color:var(--ai-ink)}.tag.man{color:#78350f}.tag.ok{color:#065f46}.tag.bad{color:#881337}
/* 總覽數字：白色卡片 */
.figs{border:0;gap:16px}
.figs div,.figs div:first-child{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 18px;font-size:13.5px;color:var(--mute)}
.figs b{font-family:var(--head);font-size:30px;font-weight:700;color:var(--ink);margin-bottom:2px;font-variant-numeric:tabular-nums;line-height:1.25}
.figs .man{border:1.5px solid var(--ai)}.figs .man b{color:var(--ai)}
/* 監督紀錄 */
.figs.ov span{display:block;font-size:13.5px;color:var(--mute)}
.figs.ov b{margin:8px 0 4px}.figs.ov b.txt{font-size:24px;color:#94a3b8;font-weight:700;line-height:1.6}
.figs.ov small{display:block;font-size:12.5px;color:#64748b;line-height:1.5}
.figs.ov .ok b,.figs.ov .bad b{font-size:24px;line-height:1.6}.figs.ov .ok b{color:var(--ok)}.figs.ov .bad b{color:var(--bad)}
.ov-empty{color:#64748b;font-size:14px;background:var(--soft);border-radius:10px;padding:12px 14px;margin:0}
.ov-group{font-size:15px;margin:14px 0 6px}
/* 七步驟：方塊，已完成綠框、目前藍框 */
.steps{gap:8px;margin:2px 0 6px}
.step{border:0;border-radius:0;background:transparent;padding:16px 4px 0 0;position:relative}
.step:before{content:"";position:absolute;top:0;left:0;right:0;height:4px;border-radius:3px;background:#d4d4d8}
.step b{font-size:13.5px;color:#52525b;font-weight:600}
.step span{font-size:12.5px;color:#71717a}
.step.done:before{background:var(--ai)}.step.done b{color:var(--ink)}.step.done span{color:var(--mute)}
.step.done b:after{content:" ✓";color:var(--ai)}
.step.now:before{background:#f59e0b;height:6px;top:-1px;box-shadow:0 0 0 3px rgba(245,158,11,.18)}
.step.now b{color:#92400e}.step.now .h{color:#92400e;font-weight:600}
.mini i{border-radius:3px}
/* 進度條：已完成藍色，等你處理的那一格用和任務標籤相同的琥珀色，並輕微閃動 */
.mini i.now{background:#f59e0b;animation:blink 1.6s ease-in-out infinite}
@keyframes blink{0%,100%{opacity:1}50%{opacity:.45}}
/* 目前步驟的說明卡 */
.turn{background:#fff;border:1px solid var(--line);border-radius:16px;padding:20px 24px}
.turn .who{display:inline-block;background:var(--ai-bg);color:var(--ai-ink);font-weight:500;font-size:12.5px;padding:2px 10px;border-radius:6px}
.turn h2{font-family:var(--head);font-weight:700;font-size:25px;margin:8px 0 6px}
.turn.ok{border-color:#34d399}.turn.ok .who{background:var(--ok-bg);color:#065f46}
.turn.ai{border-color:var(--ai)}
.how b{color:var(--ai)}
/* 步驟說明：第一行灰色小字、第二行標題、第三行三欄說明（白底、欄間細線） */
.turn.guide{display:block;background:transparent;border:0;border-radius:0;padding:0 0 4px}
.turn.guide .who{display:block;background:transparent;padding:0;color:#71717a;font-size:13px;font-weight:500}
.turn.guide h2{margin:2px 0 10px;font-size:26px}
.gsteps{list-style:none!important;margin:0!important;padding:0!important;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));
 background:#fff;border:1px solid var(--line);border-radius:14px}
.gsteps li{margin:0!important;padding:10px 16px;font-size:14px;line-height:1.55;border-left:1px solid var(--line)}
.gsteps li:first-child{border-left:0}
.gsteps b{display:flex;align-items:center;gap:6px;font-size:13px;color:var(--ai);font-weight:600;margin-bottom:3px}
.gsteps i{font-style:normal;font-family:var(--mono);font-size:12px;color:#a1a1aa}
.gsteps span{color:var(--ink)}
@media(max-width:900px){.gsteps{grid-template-columns:minmax(0,1fr)}.gsteps li{border-left:0;border-top:1px solid var(--line)}.gsteps li:first-child{border-top:0}}
/* 履歷分析：優勢／缺口兩張卡 */
.scr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:4px 0 12px}
.scr-col{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 18px 6px}
.scr-col header{display:flex;align-items:center;gap:8px;font-weight:700;font-size:15px;padding-bottom:10px;border-bottom:1px solid var(--line)}
.scr-col .ico{width:22px;height:22px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700}
.scr-col.good .ico{background:var(--ok-bg);color:var(--ok)}.scr-col.gap .ico{background:var(--man-bg);color:var(--man)}
.scr-col header em{margin-left:auto;font-style:normal;font-family:var(--mono);font-size:12px;color:#71717a;background:var(--soft);border-radius:999px;padding:1px 9px}
.scr-list{list-style:none!important;margin:0!important;padding:0!important}
.scr-list li{margin:0!important;padding:11px 0;border-top:1px solid var(--line)}.scr-list li:first-child{border-top:0}
.scr-list p{margin:0;font-size:14.5px;line-height:1.55;color:var(--ink)}
.scr-list .qt{display:block;margin-top:6px;padding-left:10px;border-left:2px solid #a7f3d0;font-size:13.5px;line-height:1.6;color:var(--mute)}
.scr-col.gap .scr-list p{position:relative;padding-left:14px}
.scr-col.gap .scr-list p:before{content:"";position:absolute;left:0;top:.65em;width:6px;height:6px;border-radius:50%;background:#f59e0b}
.scr-col>.mute{padding:10px 0 8px}
@media(max-width:900px){.scr{grid-template-columns:minmax(0,1fr)}}
/* 評估：每項職能一張精簡卡片 */
.evc{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 18px 12px;margin:0 0 12px}
.evc header{display:flex;align-items:baseline;gap:10px;margin-bottom:8px}
.evc header b{font-size:16px;font-weight:700}
.evc header .cnt{margin-left:auto;font-size:12.5px;color:#71717a}
.evq{list-style:none!important;margin:0 0 4px!important;padding:0!important}
.evq li{margin:0 0 10px!important;padding-left:12px;border-left:2px solid #c7d2fe}
.evq .qt{display:block;font-size:14.5px;line-height:1.65;color:var(--ink)}
.evq .meta{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-top:2px;font-size:12.5px;color:#71717a}
.evq details.ctx{margin:0;font-size:12.5px}.evq details.ctx[open]{flex-basis:100%}
.evn{display:grid;grid-template-columns:auto minmax(0,1fr);gap:10px;align-items:baseline;margin-top:6px}
.evn .k{font-size:12px;font-weight:600;border-radius:6px;padding:1px 8px;background:var(--soft);color:var(--mute);white-space:nowrap}
.evn .k.good{background:var(--ok-bg);color:#065f46}.evn .k.gap{background:var(--man-bg);color:#78350f}
.evn p{margin:0;font-size:14px;line-height:1.6;color:var(--mute)}
.evc footer{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin-top:12px;padding-top:10px;border-top:1px dashed var(--line);font-size:14px}
.evc footer .runs{display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px}
/* 結果報告：每位候選人一張卡，數字靠右對齊 */
.res-list{display:grid;gap:10px;margin:4px 0 10px}
.res{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 18px}
.res-main{display:block}
.res-who{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px}
.res-who .cid{font-family:var(--head);font-size:18px;font-weight:700;color:var(--ink);margin:0}
.res-who .why{flex-basis:100%;margin:2px 0 0;font-size:14px;color:var(--mute);line-height:1.55}
.res-m{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:14px 0 0;background:#fafafb;border:1px solid var(--line);border-radius:10px;overflow:hidden}
.res-m div{text-align:left;padding:10px 16px;border-left:1px solid var(--line)}
.res-m div:first-child{border-left:0}
.res-m dt{font-size:12.5px;color:#71717a;margin:0}
.res-m dd{margin:2px 0 0;font-size:20px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--ink);line-height:1.3}
.res-m dd small{font-size:12.5px;font-weight:500;color:#71717a}
.res-m .na{font-size:14px;font-weight:500;color:#a1a1aa}
.res .note{margin:10px 0 0;padding:8px 12px;background:var(--man-bg);color:#78350f;border-radius:8px;font-size:13.5px}
.ui .res-m,.ui .res-m div{padding-inline-start:0}.ui .res-m div{padding:10px 16px!important}
@media(max-width:640px){.res-m{grid-template-columns:repeat(2,minmax(0,1fr))}.res-m div:nth-child(3){border-left:0}.res-m div:nth-child(n+3){border-top:1px solid var(--line)}}
.side-h{font-family:var(--head);font-size:16px!important;margin:6px 0 10px!important}
/* 案件摘要：重點數字、目錄、卡片結論 */
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:6px 0 14px}
.kpis div{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 18px}
.kpis b{display:block;font-family:var(--head);font-size:28px;font-weight:700;line-height:1.2;font-variant-numeric:tabular-nums}
.kpis b small{font-size:13px;font-weight:600;color:#71717a;margin-left:4px}
.kpis span{display:block;font-size:13px;color:var(--mute);margin-top:2px}
.kpis .man b{color:var(--man)}
.audit-head{margin:2px 0 10px}
.st-key-audit-log{background:#fff;max-height:460px;overflow-y:auto;padding:6px 18px!important}
.st-key-audit-log .log li{grid-template-columns:48px 10px minmax(0,1fr);padding:9px 0;border-bottom:1px solid var(--soft)}
.st-key-audit-log .log li:last-child{border-bottom:0}
.st-key-audit-log .log .man span{color:var(--man);font-weight:600}
.st-key-audit-log .log .bad span{color:var(--bad)}
.toc{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 18px}
.toc a{display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border:1px solid var(--line);border-radius:999px;background:#fff;color:var(--ink);font-size:14px;text-decoration:none;transition:border-color .15s ease,background .15s ease}
.toc a:hover{border-color:var(--ai);background:#f8faff;color:var(--ai)}
.toc i{font-style:normal;width:20px;height:20px;border-radius:50%;background:var(--ai);color:#fff;font-size:11.5px;font-weight:700;display:flex;align-items:center;justify-content:center}
.card{scroll-margin-top:84px;margin-bottom:16px}
.card .lead{font-size:16px;line-height:1.7;color:var(--ink);margin:10px 0 16px;padding-bottom:16px;border-bottom:1px solid var(--line)}
details.more{margin-top:14px;border:1px solid var(--line);border-radius:10px;padding:10px 14px;background:#fff}
details.more summary{cursor:pointer;color:var(--ai);font-size:14px;font-weight:500}
details.more[open] summary{margin-bottom:10px}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
/* 左欄標頭：標明這是 AI 整理、要你檢查的內容 */
.colhead{display:flex;align-items:center;gap:10px;padding:0 0 10px;margin:0 0 6px;border-bottom:1px solid var(--line);font-size:14px;color:var(--mute)}
.colhead b{font-family:var(--head);font-size:18px;color:var(--ink)}
/* 卡片、表格、引用 */
.card{border:1px solid var(--line);border-radius:16px;padding:22px 24px 24px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.card .n{background:var(--ai)}
.card h3{font-family:var(--head);font-weight:700}
table.t th{border-bottom:1px solid var(--edge);font-weight:500;font-size:13px}
table.t td{border-bottom:1px solid var(--line)}
blockquote.q{background:var(--soft);border:1px solid var(--line);border-left:3px solid var(--edge);border-radius:10px;padding:10px 14px}
.seen{border:1px solid var(--line);border-radius:10px}
.relay{border-color:var(--line)}
.alert{border-radius:10px;border-left:4px solid var(--bad)}.alert.note{border-left-color:#d97706}.alert.fine{border-left-color:var(--ok)}
.msg{border-radius:12px}
.vs>div{border-radius:12px}
.lines>div{border-top-width:3px}.lines>div:last-child{border-color:var(--ai)}
/* AI 與人分工圖 */
.flow{gap:10px}
.flow div{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px;gap:6px}
.flow span{background:var(--ai-bg);color:var(--ai-ink);border-radius:6px;padding:3px 7px;font-size:12px;margin-bottom:0}
.flow em{background:var(--soft);color:var(--ink);border-radius:6px;margin:auto 0 0;padding:4px 7px;font-size:12px}
/* 頂部列 */
.topbar{position:fixed;top:0;left:0;right:0;height:64px;z-index:999990;background:#fff;border-bottom:1px solid var(--line);
 display:flex;align-items:center;gap:10px;padding:0 24px;font-family:'Instrument Sans','Noto Sans TC',sans-serif}
.topbar .logo{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,#3b82f6,#1d4ed8);color:#fff;display:flex;align-items:center;justify-content:center;font-size:14px;box-shadow:0 1px 2px rgba(29,78,216,.3)}
.topbar b{font-size:15.5px;font-weight:700;color:var(--ink);letter-spacing:-.1px}
.topbar .crumb{color:#3f3f46;font-size:14px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.topbar .crumb:before{content:"/";margin:0 10px 0 2px;color:#d4d4d8;font-weight:400}
.topbar .mode{margin-left:auto;flex:none}.topbar .mode .tag{border-radius:999px;padding:3px 10px;font-size:12.5px}
/* 動態 */
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgba(37,99,235,.28)}50%{box-shadow:0 0 0 6px rgba(37,99,235,0)}}
/* 只有進場動畫；不能點的卡片沒有滑過效果，避免誤以為可以點 */
.mini i.done,.mini i.now,.bar i u{transform-origin:left}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""

# Streamlit 外框：頂部列、側欄、卡片容器、按鈕
SHELL_CSS = """
.stApp{font-family:'Instrument Sans','Noto Sans TC',sans-serif}
h1,h2,h3{font-family:'Mulish','Noto Sans TC',sans-serif!important}
h1{font-weight:700!important;letter-spacing:-.4px}
.block-container{padding-top:84px!important;max-width:1240px}
/* 標題旁的連結圖示（Streamlit 預設的段落錨點）用不到，隱藏 */
[data-testid="stHeaderActionElements"]{display:none!important}
/* Streamlit 頁首只留「展開側欄」按鈕，透明疊在頂部列上 */
header[data-testid="stHeader"]{background:transparent;height:64px;z-index:999991;pointer-events:none}
header[data-testid="stHeader"] button{pointer-events:auto}
[data-testid="stToolbarActions"],[data-testid="stMainMenu"],[data-testid="stAppDeployButton"],[data-testid="stDecoration"],[data-testid="stStatusWidget"]{display:none!important}
[data-testid="stToolbar"]{background:transparent}
/* 載入中：頂端一條藍色進度條，讓使用者知道點了有反應（雲端免費主機較慢）；0.15 秒內完成就不出現，避免閃爍 */
.stApp[data-test-script-state="running"]::before{content:"";position:fixed;top:0;left:0;height:3px;width:40%;z-index:1000002;
  background:linear-gradient(90deg,transparent,var(--ai,#2563eb),transparent);opacity:0;animation:loadbar 1.1s .15s ease-in-out infinite}
@keyframes loadbar{0%{left:-40%;opacity:1}100%{left:100%;opacity:1}}
.stApp[data-test-script-state="running"] [data-testid="stSidebar"] button{cursor:progress}
/* 側欄開關：傳統的三條線（☰），固定在頂部列最左邊，收合與展開都在同一個位置 */
[data-testid="stExpandSidebarButton"],[data-testid="stSidebarCollapseButton"] button{position:fixed!important;left:14px;top:14px;z-index:1000001;width:36px;height:36px;display:flex!important;align-items:center;justify-content:center;background:transparent;border:0;border-radius:8px}
[data-testid="stExpandSidebarButton"]:hover,[data-testid="stSidebarCollapseButton"] button:hover{background:var(--soft)}
[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"],[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"]{font-size:0!important;color:var(--ink)!important}
[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"]::after,[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"]::after{content:"menu";font-size:22px}
.topbar{padding-left:64px!important}
[data-testid="stExpandSidebarButton"]:focus,[data-testid="stSidebarCollapseButton"] button:focus{background:transparent;box-shadow:none;outline:none}
[data-testid="stExpandSidebarButton"]:focus-visible,[data-testid="stSidebarCollapseButton"] button:focus-visible{outline:2px solid var(--ai);outline-offset:1px}
[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"]::after,[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"]::after{color:#3f3f46}
/* 側欄收起時，內容往左展開、填滿整個寬度 */
.stApp:has([data-testid="stExpandSidebarButton"]) [data-testid="stSidebar"]{min-width:0!important;width:0!important;max-width:0!important;border:0}
.stApp:has([data-testid="stExpandSidebarButton"]) .block-container{max-width:none!important;padding-left:48px!important;padding-right:48px!important}
/* 側欄：窄、可收合、在頂部列下方 */
[data-testid="stSidebar"]{border-right:1px solid var(--line);top:64px!important;height:calc(100vh - 64px)!important;
 width:256px!important;min-width:256px!important;max-width:256px!important}
[data-testid="stSidebarCollapseButton"]{display:flex!important;visibility:visible!important}
[data-testid="stSidebarHeader"]{height:6px;min-height:0;padding:0}
[data-testid="stSidebarUserContent"]{padding:0 12px 16px}
[data-testid="stSidebar"] .stButton button{font-size:14px;padding:6px 10px;min-height:36px;transition:background .15s ease}
[data-testid="stSidebar"] .stButton button[kind="secondary"]{background:var(--ai-bg);border-color:transparent;color:var(--ai-ink);font-weight:600}
[data-testid="stSidebar"] .stButton button[kind="tertiary"]:hover{background:var(--soft)}
/* 側欄案件：兩行對齊、不亂斷行，太長用「…」 */
[data-testid="stSidebar"] .stButton button p{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:1.35;margin:0}
[data-testid="stSidebar"] .stButton{margin-bottom:0}

/* 卡片容器：白底大圓角，滑過浮起 */
[class*="st-key-ov-"],[class*="st-key-fit-row-"],[class*="st-key-fit-ask-"],.st-key-decide{background:#fff;border-radius:16px!important;border-color:var(--line)!important}
/* 「你的決定」面板：藍框 */
.st-key-decide{border:1px solid var(--line)!important;border-radius:16px!important;box-shadow:0 10px 28px rgba(15,23,42,.08)}
.st-key-work{background:#fff;border-radius:16px!important;border-color:var(--line)!important;padding:18px 22px!important}
/* 「你的決定」固定在原位、完整展開：不跟著捲動，切換左邊分頁時也不會跳動或被截斷 */
[data-testid="stLayoutWrapper"]:has(>.st-key-decide){position:static!important}.st-key-decide{max-height:none!important;overflow:visible!important}
/* 「你的決定」裡的選項做成按鈕樣式，選到的變藍 */
.st-key-decide [role="radiogroup"] label{border:1px solid var(--edge);border-radius:8px;padding:5px 12px 5px 8px;margin:0 6px 6px 0;background:#fff;transition:background .15s ease,border-color .15s ease;cursor:pointer}
.st-key-decide [role="radiogroup"] label:hover{border-color:var(--ai);background:#f8faff}
.st-key-decide [role="radiogroup"] label:has(input:checked){border-color:var(--ai);background:var(--ai-bg);color:var(--ai-ink);font-weight:600}
[data-testid="stExpander"] details{background:#fff;border-radius:14px}
/* Streamlit 內建提醒框：左側加同色粗邊，比較醒目 */
[data-testid="stAlertContainer"]{border-left:4px solid currentColor;border-radius:10px;padding:10px 16px}
[class*="st-key-ov-"]{padding:20px 24px!important}
[class*="st-key-ov-"] h3{font-size:1.15rem!important;padding:0 0 4px!important}
/* 並排的兩張卡等高 */
[data-testid="stLayoutWrapper"]:has(>[class*="st-key-ov-"]){flex:1 1 auto}
[data-testid="stColumn"] [class*="st-key-ov-"]{height:100%}
[data-testid="stExpander"] summary{transition:background .15s ease}[data-testid="stExpander"] summary:hover{background:#f8faff}
/* 確認視窗：畫面正中央、白底、深灰遮罩；內容靠左，按鈕在右下 */
[data-testid="stDialog"]{align-items:center!important;background:rgba(15,23,42,.45)!important}
[data-testid="stDialog"]>div{background:#fff!important;margin:0 auto!important;border-radius:18px!important;box-shadow:0 24px 60px rgba(15,23,42,.28)}
/* 視窗最高到畫面高度：標題與關閉鈕固定在上方，內容在視窗裡捲動（避免長內容把關閉鈕推出畫面） */
[data-testid="stDialog"] [role="dialog"]{max-height:calc(100vh - 48px);display:flex;flex-direction:column}
[data-testid="stDialog"] [role="dialog"]>div:last-child{overflow-y:auto;min-height:0;flex:1 1 auto}
[data-testid="stDialog"] [role="dialog"]>button[aria-label="Close"]{z-index:2;background:#fff;border-radius:8px}
[data-testid="stDialog"] .dnote{color:var(--mute);font-size:15px;line-height:1.7;margin:0 0 14px}
[data-testid="stDialog"] .dnote b{color:var(--bad);font-weight:600;white-space:nowrap}
[data-testid="stDialog"] .dcase{display:grid;gap:8px;max-height:220px;overflow-y:auto}
[data-testid="stDialog"] .dcase div{background:var(--soft);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
[data-testid="stDialog"] .dcase b{display:block;font-size:16px;font-weight:600;color:var(--ink)}
[data-testid="stDialog"] .dcase span{display:block;font-family:var(--mono);font-size:12.5px;color:#64748b;margin-top:2px}
/* 「永久刪除」勾選後變紅色 */
[data-testid="stDialog"] [class*="-go"] button[kind="primary"]:not(:disabled){background:#be123c;border-color:#be123c}
[data-testid="stDialog"] [class*="-go"] button[kind="primary"]:not(:disabled):hover{background:#9f1239;border-color:#9f1239;box-shadow:0 6px 16px rgba(190,18,60,.28)}
/* 按過送出卻漏選的地方：紅框 */
[class*="st-key-must-"]{border:1.5px solid var(--bad);border-radius:10px;padding:8px 10px 2px;background:#fff5f6}
[class*="st-key-must-"] [data-testid="stWidgetLabel"] p{color:var(--bad);font-weight:600}
/* 按鈕 */
.stButton button,.stDownloadButton button,.stFormSubmitButton button{border-radius:10px;transition:background .15s ease,color .15s ease,border-color .15s ease,transform .15s ease,box-shadow .15s ease}
.stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"]{font-weight:600}
.stButton button:hover,.stDownloadButton button:hover{transform:translateY(-1px)}
.stButton button[kind="primary"]:hover{box-shadow:0 6px 16px rgba(37,99,235,.28)}
[data-testid="stSidebar"] .stButton button:hover{transform:none}
/* 刪除按鈕：滑過時用淺紅色，提醒這是刪除 */
[class*="st-key-del-"][class*="-open"] button:hover{background:#ffe4e6;border-color:#fda4af;color:#be123c}
/* 示範模式的 Agent 進度：浮在畫面右下角，不論捲到哪裡都看得到 */
.st-key-agent-run{position:fixed;right:28px;bottom:28px;width:400px;max-height:60vh;overflow-y:auto;z-index:1000;background:#fff;border-radius:14px;box-shadow:0 12px 32px rgba(15,23,42,.18);opacity:1!important}
.st-key-agent-run [data-testid="stExpander"] details{border:0}
.st-key-agent-run [data-testid="stMarkdownContainer"] p{font-size:14px;margin:0}
/* 分段標題、原始需求、職缺摘要、AI 的問題 */
.sec{display:flex;align-items:center;gap:8px;font-size:15.5px;font-weight:700;color:var(--ink);margin:6px 0 10px;padding:0}
.sec~.sec,.ui+.ui .sec{margin-top:22px}
.sec i{font-style:normal;flex:none;width:22px;height:22px;border-radius:50%;background:var(--ai-bg);color:var(--ai-ink);font-size:12px;font-weight:700;display:inline-flex;align-items:center;justify-content:center}
.req{background:#fafafb;border:1px solid var(--line);border-radius:12px;padding:4px 18px}
.req p{margin:0;padding:9px 0;border-bottom:1px dashed var(--line);font-size:15px;line-height:1.6;color:var(--ink)}
.req p:last-child{border-bottom:0}
.jd-meta{display:grid;grid-template-columns:76px minmax(0,1fr);gap:10px 14px;margin:4px 0 18px;padding:14px 16px;border:1px solid var(--line);border-radius:12px;font-size:15px;line-height:1.6}
.jd-meta dt{color:var(--mute);font-weight:600;font-size:13.5px;padding-top:1px}
.jd-meta dd{margin:0;color:var(--ink)}
.ask{background:#f5f7ff;border:1px solid #c7d2fe;border-radius:12px;padding:12px 14px;margin:8px 0 8px}
.ask span{display:block;font-size:12.5px;font-weight:700;color:var(--ai);letter-spacing:.02em}
.ask p{margin:4px 0 0;font-size:15px;font-weight:600;color:var(--ink);line-height:1.6}
/* 整體間距收緊：區塊之間 0.75rem，分頁標籤與內容之間更近 */
[data-testid="stMain"] [data-testid="stVerticalBlock"]{gap:.75rem}
[data-testid="stMain"] [data-baseweb="tab-panel"]{padding-top:.35rem}
.st-key-decide{padding:18px 20px!important}
/* 重新整理畫面時不要淡出再淡入（按按鈕、填入示範內容時畫面會閃） */
[data-stale="true"],[data-testid="stElementContainer"][data-stale="true"]{opacity:1!important;transition:none!important}
/* 完整資料與報告：每個分頁的內容放在白色卡片上 */
[class*="st-key-pane-"]{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 22px!important;margin-top:4px}
[class*="st-key-pane-"] .kpis div,[class*="st-key-pane-"] .figs div{background:#fafafb}
/* 右側：候選人與最近動態各一張白卡；動態改成有連線的時間軸 */
.st-key-side-people,.st-key-side-log{background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 16px!important;gap:.5rem!important}
.st-key-side-people .side-h,.st-key-side-log .side-h{font-size:15px!important;margin:0 0 4px!important;padding:0!important}
.st-key-side-people .people div{padding:5px 0}.st-key-side-people .people div:last-child{border-bottom:0}
.st-key-side-people [data-testid="stExpander"] summary{padding:6px 12px;font-size:13.5px}
.st-key-side-log .log{position:relative;margin:4px 0 0!important}
.st-key-side-log .log li{grid-template-columns:10px minmax(0,1fr);grid-template-areas:"dot text" "dot time";column-gap:10px;row-gap:0;padding:0 0 9px;border:0;position:relative}
.st-key-side-log .log li:before{content:"";position:absolute;left:4px;top:12px;bottom:-2px;width:2px;background:var(--line)}
.st-key-side-log .log li:last-child{padding-bottom:4px}.st-key-side-log .log li:last-child:before{display:none}
.st-key-side-log .log i{grid-area:dot;margin-top:5px;width:10px;height:10px;box-shadow:0 0 0 3px #fff;position:relative;z-index:1}
.st-key-side-log .log span{grid-area:text;font-size:13.5px;line-height:1.4;color:var(--ink)}
.st-key-side-log .log .man span{font-weight:600}.st-key-side-log .log .bad span{color:var(--bad)}
.st-key-side-log .log time{grid-area:time;font-size:11.5px;line-height:1.4;color:#8b8b94}
.legend{display:flex;flex-wrap:wrap;gap:4px 12px;margin-top:6px;padding-top:8px;border-top:1px solid var(--soft);font-size:12.5px;color:var(--mute)}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend i{width:8px;height:8px;border-radius:50%;background:var(--ai)}
.legend .man i{background:var(--man)}.legend .bad i{background:var(--bad)}
/* 參考 Linear／Vercel／Stripe：標題粗細 700、層級靠字級與留白、灰底頁面上放白色卡片 */
h1{font-size:30px!important;letter-spacing:-.3px}
[data-testid="stMain"] h3{font-size:18px!important;font-weight:700!important}
.st-key-decide h4,.colhead b{font-size:17px!important;font-weight:700!important}
.st-key-decide h4{margin:0 0 10px!important;padding:0!important}
[data-testid="stMain"] [class*="st-key-ov-"] h3{padding-bottom:10px!important}
.st-key-dmpage-head,.st-key-dmpage-sec1,.st-key-dmpage-sec2,.st-key-dmpage-sec3{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 22px!important}
.tip{background:#fffbeb;border:1px solid #fde68a;border-radius:12px;padding:12px 16px;font-size:14.5px;line-height:1.65}
.tip b{display:block;color:#92400e;margin-bottom:4px}
.tip ul{margin:0;padding-left:18px}.tip li{margin:2px 0}.tip p{margin:0;color:var(--ink)}
/* 選項對齊：直排的選項一樣寬（撐滿），橫排的平均分配寬度 */
.st-key-decide [role="radiogroup"][aria-orientation="vertical"]{align-items:stretch}
.st-key-decide [role="radiogroup"][aria-orientation="vertical"] label{width:100%;margin-right:0!important}
.st-key-decide [data-testid="stElementContainer"]:has(.stRadio),.st-key-decide .stRadio,.st-key-decide .stRadio>div,.st-key-decide [role="radiogroup"]{width:100%!important;max-width:100%!important}
.st-key-decide [role="radiogroup"][aria-orientation="vertical"]>div{width:100%}
.st-key-decide [role="radiogroup"][aria-orientation="horizontal"]{display:grid!important;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:6px}
.st-key-decide [role="radiogroup"][aria-orientation="horizontal"] label>div:last-child{white-space:nowrap}
.st-key-decide [role="radiogroup"][aria-orientation="horizontal"] label{margin:0!important;justify-content:flex-start}
/* 下拉選單（新版 Streamlit 用 react-aria）也改成白底、深一點的外框 */
.stSelectbox .react-aria-ComboBox>div,.stMultiSelect .react-aria-ComboBox>div{background:#fff!important;border:1px solid var(--edge)!important;border-radius:10px}
.stSelectbox .react-aria-ComboBox>div:hover{border-color:#a1a1aa!important}
.stSelectbox .react-aria-ComboBox>div:focus-within{border-color:var(--ai)!important;box-shadow:0 0 0 3px rgba(37,99,235,.15)}
/* 側欄重新設計：分組標題、緊湊的選單、底部固定的設定區 */
[data-testid="stSidebarUserContent"]>div>[data-testid="stVerticalBlock"],[data-testid="stSidebarUserContent"]>[data-testid="stVerticalBlock"]{min-height:calc(100vh - 64px - 24px);gap:14px}
.st-key-side-nav,.st-key-side-recent{gap:2px!important}
.nav-h{font-size:12px;font-weight:600;color:#8b8b94;margin:10px 10px 4px;letter-spacing:.02em}
[data-testid="stSidebar"] .stButton button{border-radius:8px;justify-content:flex-start;gap:4px;min-height:34px;padding:6px 10px;border:0!important}
[data-testid="stSidebar"] .stButton button [data-testid="stIconMaterial"]{color:#71717a;font-size:18px}
[data-testid="stSidebar"] .stButton button[kind="secondary"] [data-testid="stIconMaterial"]{color:var(--ai)}
.st-key-side-recent .stButton button{padding:6px 10px;min-height:44px}
.st-key-side-recent .stButton button p{font-size:13.5px;font-weight:500}
.st-key-side-recent .stButton button p span,.st-key-side-recent .stButton button p small{font-weight:400!important;color:#8b8b94!important}
.st-key-sidemode p{margin:0!important}.st-key-sidemode [data-testid="stElementContainer"]:empty{display:none}
[class*="st-key-nav-wait-"] [data-testid="stIconMaterial"]{color:#d97706!important}
[class*="st-key-nav-busy-"] [data-testid="stIconMaterial"]{color:var(--ai)!important}
[class*="st-key-nav-done-"] [data-testid="stIconMaterial"]{color:var(--ok)!important}
.st-key-side-foot{margin-top:auto;border-top:1px solid var(--line);padding-top:12px;gap:8px!important}
.st-key-sidemode{background:var(--soft);border-radius:10px;padding:10px 12px!important;gap:2px!important}
.st-key-sidemode [data-testid="stCaptionContainer"]{margin:0;font-size:12.5px}
.st-key-side-foot [data-testid="stExpander"] summary{padding:6px 10px;font-size:13.5px}
/* 重新整理時不要因瀏覽器的捲動錨定而讓畫面位移 */
[data-testid="stMain"],[data-testid="stSidebarContent"]{overflow-anchor:none}
/* 側欄 v2（參考 shadcn／Linear）：256px 寬、每項 36px、項目間 4px、群組間 20px、底部設定固定在最下方 */
[data-testid="stSidebarUserContent"]{padding:4px 12px 16px!important}
[data-testid="stSidebarUserContent"]>div>[data-testid="stVerticalBlock"],[data-testid="stSidebarUserContent"]>[data-testid="stVerticalBlock"]{gap:20px!important;min-height:calc(100vh - 64px - 24px)}
.st-key-side-nav,.st-key-side-recent{gap:4px!important}
.nav-h{font-size:12px!important;font-weight:500!important;color:#71717a!important;margin:12px 8px 4px!important;letter-spacing:0!important}
[data-testid="stSidebar"] .stButton button{min-height:36px!important;padding:0 10px!important;border-radius:8px!important;gap:10px!important;font-size:14px!important}
[data-testid="stSidebar"] .stButton button p{font-size:14px!important;line-height:1.4!important}
[data-testid="stSidebar"] .stButton button [data-testid="stIconMaterial"]{font-size:18px!important}
[data-testid="stSidebar"] .stButton button[kind="secondary"]{background:#eef2ff!important;color:#1e40af!important;font-weight:600}
.st-key-side-recent .stButton button{min-height:52px!important;padding:6px 10px!important;align-items:center}
.st-key-side-recent .stButton button p{font-size:14px!important;font-weight:500!important;line-height:1.45!important}
[data-testid="stLayoutWrapper"]:has(>.st-key-side-foot){margin-top:auto}
.st-key-side-foot{margin-top:0!important;border-top:1px solid var(--line);padding-top:14px!important;gap:10px!important}
.st-key-sidemode{background:#f8f8f9!important;border:1px solid var(--line);border-radius:10px;padding:12px 14px!important;gap:4px!important}
.st-key-side-foot [data-testid="stExpander"] details{border:0!important;background:transparent}
.st-key-side-foot [data-testid="stExpander"] summary{padding:8px 10px!important;font-size:14px;color:#52525b;border-radius:8px}
/* 可點的步驟列：外觀沿用原本的步驟列（上方色條＋兩行文字），已完成的可以點 */
.st-key-stepbar{gap:8px!important;margin:2px 0 6px;flex-wrap:nowrap}
.st-key-stepbar>div{flex:1 1 0;min-width:0}
.st-key-stepbar .stButton button{display:block;width:100%;text-align:left;padding:14px 6px 6px 0!important;min-height:0;border:0!important;border-radius:0!important;background:transparent!important;position:relative;box-shadow:none!important}
.st-key-stepbar .stButton button:before{content:"";position:absolute;top:0;left:0;right:0;height:4px;border-radius:3px;background:#d4d4d8}
.st-key-stepbar .stButton button p{font-size:13.5px;line-height:1.35;margin:0;text-align:left;white-space:normal}
.st-key-stepbar .stButton button p small,.st-key-stepbar .stButton button p span{font-size:12px!important;font-weight:400}
.st-key-stepbar [class*="st-key-stepbtn-done-"] button:before{background:var(--ai)}
.st-key-stepbar [class*="st-key-stepbtn-done-"] button p{color:var(--ink)}
.st-key-stepbar [class*="st-key-stepbtn-done-"] button p small,.st-key-stepbar [class*="st-key-stepbtn-done-"] button p span{color:var(--ai)!important}
.st-key-stepbar [class*="st-key-stepbtn-done-"] button:hover p{color:var(--ai)}
.st-key-stepbar [class*="st-key-stepbtn-done-"] button:hover:before{height:6px;top:-1px}
.st-key-stepbar [class*="st-key-stepbtn-now-"] button:before{background:#f59e0b;height:6px;top:-1px;box-shadow:0 0 0 3px rgba(245,158,11,.18)}
.st-key-stepbar [class*="st-key-stepbtn-now-"] button p{color:#92400e!important}
.st-key-stepbar [class*="st-key-stepbtn-todo-"] button p{color:#71717a!important}
.st-key-stepbar button:disabled{opacity:1!important;cursor:default}
/* 回顧視窗 */
.rv-title{font-size:20px!important;margin:0 0 6px!important}
.ui h4.rv-h{display:inline-flex;font-size:13.5px!important;font-weight:700;border-radius:8px;padding:5px 12px!important;margin:16px 0 8px!important;line-height:1.4}
.rv-h.ai{background:var(--ai-bg);color:var(--ai-ink)}.rv-h.man{background:var(--man-bg);color:#7c2d12}
.rv-dec{border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin-bottom:10px;background:#fff}
.st-key-rv-ai,.st-key-rv-man{border-radius:14px;padding:14px 18px 16px!important;gap:10px!important}
.st-key-rv-ai{border:1px solid #c7d2fe;background:#fafbff}
.st-key-rv-man{border:1px solid #fde68a;background:#fffdf7;margin-top:6px}
.ui h4.rv-h{margin:0 0 2px!important}
.ui .jd-meta{padding:12px 18px!important}
.jd-skills table{table-layout:fixed;width:100%}
.jd-skills th:nth-child(1){width:28%}.jd-skills th:nth-child(2){width:88px}
.rv-dec p{margin:0 0 6px}
/* 層次：灰底頁面 → 白色卡片 → 白色輸入框＋較深外框，焦點時藍框 */
[data-testid="stForm"],.st-key-side-card{background:#fff;border:1px solid var(--line)!important;border-radius:14px;box-shadow:0 1px 3px rgba(15,23,42,.05)}
.st-key-side-card{padding:calc(1rem + 2px) 24px!important;height:100%}
.st-key-side-card h3:first-child,.st-key-side-card [data-testid="stHeadingWithActionElements"]:first-child h3{padding-top:0}
/* 建立招募案：左右兩張卡片上緣、下緣對齊 */
[data-testid="stHorizontalBlock"]:has(.st-key-side-card)>[data-testid="stColumn"]>div,[data-testid="stHorizontalBlock"]:has(.st-key-side-card)>[data-testid="stColumn"]>div>[data-testid="stVerticalBlock"]{height:100%}
[data-testid="stHorizontalBlock"]:has(.st-key-side-card) [data-testid="stForm"]{height:100%;display:flex;flex-direction:column}
[data-testid="stHorizontalBlock"]:has(.st-key-side-card) [data-testid="stLayoutWrapper"]:has(>[data-testid="stForm"]){flex:1}
[data-testid="stTextAreaRootElement"],[data-testid="stTextInputRootElement"],[data-testid="stNumberInputContainer"],[data-baseweb="select"]>div,[data-baseweb="base-input"]{background:#fff!important}
[data-testid="stTextAreaRootElement"],[data-testid="stTextInputRootElement"],[data-testid="stNumberInputContainer"],[data-baseweb="select"]>div{border:1px solid var(--edge)!important;border-radius:10px}
[data-testid="stTextAreaRootElement"]:hover,[data-testid="stTextInputRootElement"]:hover,[data-baseweb="select"]>div:hover{border-color:#a1a1aa!important}
[data-testid="stTextAreaRootElement"]:focus-within,[data-testid="stTextInputRootElement"]:focus-within,[data-testid="stNumberInputContainer"]:focus-within,[data-baseweb="select"]>div:focus-within{border-color:var(--ai)!important;box-shadow:0 0 0 3px rgba(37,99,235,.15)}
textarea::placeholder,input::placeholder{color:#8b8b94!important;opacity:1}
[data-testid="stFileUploaderDropzone"]{background:#fafafb!important;border:1.5px dashed var(--edge)!important;border-radius:12px}
[data-testid="stFileUploaderDropzone"]:hover{border-color:var(--ai)!important;background:#f5f8ff!important}
[data-testid="stWidgetLabel"] p{font-weight:600;color:var(--ink,#0f172a)}
"""


def css() -> str:
    return f'@import url("{FONTS}");{THEME_CSS}{SHELL_CSS}'


def topbar(crumb: str, mode: str) -> str:
    """固定在最上方的頂部列；mode 是已組好的標籤 HTML。"""
    return (
        f'<div class="topbar"><span class="logo">✦</span><b>AI Recruitment Team</b>'
        f'<span class="crumb">{html.escape(crumb)}</span><span class="mode">{mode}</span></div>'
    )
