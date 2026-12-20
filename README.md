# AI Recruitment Team

Agentic AI 期末專題（Group 10）：六個 AI Agent 協助 HR 整理履歷、準備面試題目、整理面試紀錄並提出評分建議。
**AI 負責整理與建議，每個重要決定都由人做。**

## 特色

- **合規疑慮不會被高分蓋過**：候選人在面試中提到有問題的做法（例如請客戶重填風險問卷），系統會單獨標出原句，由 HR 追問後決定。
- **每個分數都有依據**：引用的句子由程式逐字核對，找不到原句就退回重做。
- **AI 不知道候選人是誰**：姓名、性別、年齡、學校、婚育等資訊會先遮蔽，再交給 AI。
- **AI 不能自動淘汰任何人**：履歷沒寫到的技能只會標成「未提及」，不會當成「不會」。

## 開始使用

需要先安裝 [uv](https://docs.astral.sh/uv/)。第一次使用時：

```bash
git clone https://github.com/yun0308-glitch/ai-recruitment-team.git
cd ai-recruitment-team
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

之後每次啟動：

```bash
.venv/bin/python main.py web
```

開啟 http://localhost:8501，按「查看示範資料」，看過內容後再開始。要停止時，在終端機按 Ctrl+C。

預設是**離線模式**，不需要金鑰也不花錢。它用固定規則代替 AI，只能展示流程，**分數不能當真**；
也只認得軟體工程與理財專員的常見條件，看不懂的條件會列出來，而且不計算適配度。

### 換成真正的 AI

```bash
cp .env.example .env
```

打開 `.env` 修改後重新啟動。`.env` 不會上傳 GitHub，請不要把金鑰寫在其他檔案。

| 供應商 | `.env` 設定 | 狀態 |
|---|---|---|
| Gemini | `LLM_PROVIDER=google_genai`、`LLM_MODEL=gemini-3.5-flash-lite`、`GEMINI_API_KEY=` | 已測試 |
| Claude | `LLM_PROVIDER=anthropic`、`ANTHROPIC_API_KEY=`（模型預設 `claude-sonnet-5-5`） | 已測試，會產生費用 |
| OpenAI | `LLM_PROVIDER=openai`、`LLM_MODEL=`、`OPENAI_API_KEY=` | 未測試 |

## 流程

| 步驟 | AI 做什麼 | 人做什麼 |
|---|---|---|
| 1. 職缺定義 | 整理職缺、評分標準，排除歧視性條件 | 補充資訊，**核准職缺** |
| 2. 履歷篩選 | 遮蔽個資、比對技能、列出缺口 | **決定邀請誰面試** |
| 3. 面試規劃 | 依職缺與每個人的缺口出題 | **確認題庫** |
| 4. 真人面試 | 不參與 | 面試、取得同意、提供逐字稿 |
| 5. 面試紀錄 | 把回答對應到題目與職能 | **確認聽不清楚的地方** |
| 6. 綜合評估 | 依證據建議分數，另外標示合規疑慮 | **覆核分數，逐項處理疑慮** |
| 7. 最終決策 | 整理比較報告與建議順序 | **決定錄用、保留或不錄用** |

任何一步失敗都會退回重做，超過次數就轉交 HR。

### 示範案例

兩個案例各有三位候選人，都附履歷與面試逐字稿。人物、公司與學校都是虛構的。

| 案例 | 可以觀察什麼 |
|---|---|
| 資深後端工程師 | 「35 歲以下」的年齡限制；C02 履歷藏有給 AI 的白色小字；C03 填了婚姻、兵役與子女 |
| 銀行理財專員 | 「希望女性，未婚尤佳」的歧視條件；C02 業績亮眼，但做法有合規疑慮 |

## 架構

```mermaid
flowchart TD
  HR([HR 原始需求]) --> C{{Coordinator<br/>檢查・路由・重試}}
  C <--> A1[Job Requirement] & A2[Resume Screening<br/>每份履歷平行] & A3[Interview Planner] & A4[Interview Recorder] & A5[Evaluation]
  C <--> G[/人工關卡<br/>職缺・名單・題庫・紀錄・評估・最終決策/]
  C -- 超過重試上限 --> E[/轉交 HR/]
  E --> C
  C --> R([評估報告與建議順序])
```

| 層次 | 內容 | 程式 |
|---|---|---|
| 1 雛形 | 資料格式、五個專責 Agent、LangGraph 流程 | `schemas.py`、`agents/`、`graph.py` |
| 2 控制 | Coordinator 檢查與重試、人工關卡、斷點恢復 | `coordinator.py`、`gates.py`、`state.py` |
| 3 記憶 | 歷史職缺與題庫檢索、人工修正紀錄、稽核日誌 | `tools/store.py` |
| 4 協定 | MCP（Agent 使用工具）、A2A（Agent 互相委派） | `mcp_servers/`、`a2a_layer/`、`contracts.py` |
| 5 介面與驗證 | Streamlit 網頁、評估實驗、自動化測試 | `app.py`、`ui/`、`evaluation/`、`tests/` |

前四層的程式在 `recruitment/`。`gateway.py`（工具）與 `dispatch.py`（Agent）是兩個切換點，更換協定時不用改 Agent 或流程。
`main.py web` 會同時啟用 MCP 與 A2A，案件的「協定紀錄」分頁可看到每次委派與工具呼叫。

| MCP Server | 主要使用者 | 工具 |
|---|---|---|
| `mcp-resume-parser` | Resume Screening | 解析履歷、遮蔽個資、移除隱藏文字、技能比對 |
| `mcp-hr-knowledge` | Job Requirement、Interview Planner | 歷史職缺與題庫、技能同義詞、歧視條件檢查、人工修正紀錄 |
| `mcp-speech-align` | Interview Recorder | 逐字稿解析、語音轉文字 |
| `mcp-audit-schema` | Coordinator、Evaluation | 格式驗證、引用檢查、稽核寫入 |

## 提案要求與對應作法

| 提案要求 | 作法 |
|---|---|
| 不得自動淘汰候選人 | 沒有淘汰邏輯；退出流程只能由 HR 操作 |
| 未提及不等於不具備 | 技能只有「有佐證」「部分佐證」「未提及」三種狀態 |
| 不得自行新增必要條件 | 每項條件須逐字引用 HR 原句，查無引用即退回 |
| 每項分數須有證據 | 程式逐字比對；重試後仍找不到，就標為不確定且不給分 |
| 不得補寫聽不清楚的回答 | AI 只回傳發言編號，文字由程式帶入 |
| 先證據後分數、決策須填理由 | 畫面順序固定；理由空白無法送出 |
| 去識別化 | 個資在解析時就遮蔽，AI 與稽核日誌都看不到原文 |
| 防止履歷操縱 AI | 肉眼看不見的文字一律移除並標記 |
| 避免過度依賴 AI | 可先自己評分，鎖定後才顯示 AI 的分數；「監督紀錄」頁追蹤人工修正率 |
| 告知候選人並提供意見管道 | 可下載告知書範本；結案後可登記意見，由人重新審查 |
| 匯出至人資系統 | 可匯出 CSV、面試題本與評估報告 |
| 最小權限 | 每個 Agent 只能使用指定的工具 |

適配度與建議順序由固定公式計算，HR 可自行驗算。年資只列出供參考，不計入分數。

**與提案不同之處**：提案寫 Evaluation Agent 採較低 temperature，但 Claude Sonnet 5.5 不接受自訂 temperature，
因此改以固定模型版本、評分標準與證據檢查控制一致性，並用重複測試量測。

## 評估結果

2026-12-20 以同一套題目比較兩個模型：

| | Gemini 3.5 Flash Lite | Claude Sonnet 5.5 |
|---|---|---|
| 技能比對 F1（驗證集） | 0.92 | 0.96 |
| 評分附有效原文引用 | 9/9 | 9/9 |
| 合規疑慮：抓到／誤報 | 41/42、0/30 | 42/42、0/30 |
| 同一面試 9 次，平均分範圍 | 3.6 到 4.6 | **3.8 到 4.0** |
| 同一履歷 9 次，適配度 | **都是 87** | 71 或 79 |
| 一個理財專員示範案件 | 約 12 秒，免費方案 | 約 4 分鐘，約 0.6 美元 |

- 兩者的抓取能力接近。Claude 的面試評分較穩定，Gemini 的履歷適配度較穩定，也快得多。
- **平均分相差 1 分以內、適配度相差 10 分以內，不應視為有高下之分。**
- 兩者各有項目沒有通過穩定度門檻，完整數字與失敗項目見[評估紀錄](docs/evaluation.md)。
- 題目由開發者撰寫且數量很少，這只是初步結果，也還不能說明誰的評分較接近真人。

### 與組員評分比較（尚未收集）

1. 把 `評分表/評分表_空白.xlsx` 傳給每位組員，**看到 AI 的分數之前**各自評分（4 位候選人、18 項）。
2. 填好的檔案放回 `評分表/`，檔名為 `評分表_名字.xlsx`。這些檔案不會上傳 GitHub。
3. 執行 `.venv/bin/python -m evaluation.raters report`，結果寫入 `評分表/比較結果.md`。

## 已知限制

- **合規疑慮可能漏抓。** 候選人刻意隱瞞時系統看不出來；沒有標示不代表沒有問題。
- **個資遮蔽以規則為主**，特殊格式的姓名、學校或公司名稱可能漏網，正式使用前須抽查。掃描圖檔需先做 OCR。
- HR 打開原始履歷時，仍看得到照片與個資；AI 只會收到遮蔽後的文字。
- 錄音轉文字需另外安裝 `faster-whisper`，尚未用真實錄音測試，也不能自動分辨說話的人。
- 沒有登入功能，只適合在自己的電腦示範，不可直接對外開放。
- 告知書是範本，使用前須由公司確認內容。
- 沒有比較不同族群的錄取率，因為需要的性別等資料已被系統遮蔽，示範資料量也太少。

## 指令

前面都要加 `.venv/bin/python`。

| 指令 | 用途 |
|---|---|
| `main.py web` | 啟動網頁（加 `--local` 則不使用 MCP 與 A2A） |
| `main.py demo` | 自動走完工程師案例；加 `--case advisor` 改用理財專員 |
| `main.py demo --fault missing_competency` | 示範題目漏掉職能，被退回補題 |
| `main.py demo --fault fake_evidence` | 示範捏造引用，最後標為不確定 |
| `main.py demo --fault always_fail` | 示範一直失敗，轉交 HR |
| `main.py graph` | 輸出流程圖 |
| `main.py verify-audit` | 檢查稽核日誌有沒有被竄改 |
| `main.py purge --days 180` | 刪除超過保存期限的案件 |
| `-m pytest` | 執行自動化測試 |
| `-m evaluation.run_eval` | 執行評估實驗（使用真正的 AI 時須加 `--yes`） |
| `-m evaluation.concerns` | 測試合規疑慮的漏抓與誤報（同上） |
| `scripts/make_samples.py` | 重新產生示範履歷 |
