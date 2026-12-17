# AI Recruitment Team

Agentic AI 期末專題（Group 10）：以 LangGraph 編排六個 Agent 的招募輔助系統。
AI 負責整理與建議，五個關卡與最終錄用由人決定。

## 快速開始

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/streamlit run app.py
```

開啟 http://localhost:8501，按「使用示範資料」即可操作。
預設是 **mock 模式**：用離線規則引擎代替 LLM，不需金鑰、不花錢，但它不是 AI，只用來展示流程與測試。

### 換成真正的 LLM

`cp .env.example .env`，再修改：

| 供應商 | 設定 |
|---|---|
| Claude | `LLM_PROVIDER=anthropic`（預設 `claude-sonnet-5-5`），執行 `ant auth login` 或填 `ANTHROPIC_API_KEY` |
| Gemini | `LLM_PROVIDER=google_genai`、`LLM_MODEL=<模型名稱>`，使用 `GEMINI_API_KEY` |
| OpenAI | `LLM_PROVIDER=openai`、`LLM_MODEL=<模型名稱>`，使用 `OPENAI_API_KEY` |

## 指令

| 指令（前面加 `.venv/bin/python`） | 用途 |
|---|---|
| `main.py demo` | 自動走完整個流程（模擬 HR） |
| `main.py demo --fault missing_competency` | 題目漏掉職能 → Coordinator 打回補題 |
| `main.py demo --fault fake_evidence` | 捏造引用 → 退回兩次後改標「不確定」 |
| `main.py demo --fault always_fail` | 一直失敗 → 超過重試上限，轉交 HR |
| `main.py demo --tools mcp` | 工具改走四個 MCP Server |
| `main.py serve-agents` 後另開終端機 `main.py demo --agents a2a` | Agent 改走 A2A |
| `main.py graph` | 輸出流程圖（Mermaid） |
| `main.py verify-audit` | 驗證稽核日誌沒有被竄改 |
| `main.py purge --days 180` | 刪除超過保存期限的案件（單筆可在網頁的案件頁面按「刪除案件」） |
| `-m evaluation.run_eval` | 執行評估實驗，產生 `var/eval/<模型>/report.md`（真實 LLM 需加 `--yes`） |
| `-m pytest` | 執行測試 |

## 架構

```mermaid
flowchart TD
  HR([HR 原始需求]) --> C{{Coordinator<br/>檢查・路由・重試}}
  C <--> A1[Job Requirement] & A2[Resume Screening<br/>每份履歷平行] & A3[Interview Planner] & A4[Interview Recorder] & A5[Evaluation]
  C <--> G[/人工關卡 interrupt<br/>JD・名單・題庫・轉錄・評估・最終決策/]
  C -- 超過重試上限 --> E[/轉交 HR/]
  E --> C
  C --> R([評估報告與建議排序])
```

系統一層一層疊加，每層都能單獨切換：

| 層次 | 內容 | 程式 |
|---|---|---|
| 1 雛形 | Pydantic Schema、五個專責 Agent、State Graph | `schemas.py`、`agents/`、`graph.py` |
| 2 控制 | Coordinator 檢查與重試、人工關卡、斷點恢復 | `coordinator.py`、`gates.py`、`state.py` |
| 3 記憶 | 歷史 JD／題庫向量檢索、人工修正紀錄、雜湊鏈稽核 | `tools/store.py` |
| 4 協定 | MCP（Agent → 工具）、A2A（Agent ↔ Agent） | `mcp_servers/`、`a2a_layer/` |
| 5 介面與驗證 | Streamlit、評估實驗、自動化測試 | `app.py`、`ui/`、`evaluation/`、`tests/` |

`gateway.py`（工具）與 `dispatch.py`（Agent）是兩個切換點，換後端時 Agent 與流程圖都不用改。

## 提案要求與對應實作

| 提案要求 | 作法 |
|---|---|
| 不得自動淘汰候選人 | 沒有任何淘汰邏輯；退出流程只能由 HR 操作 |
| 未提及 ≠ 不具備 | 技能狀態只有 `matched`／`partial`／`not_mentioned` |
| 不得自行新增必要條件 | 每項技能須逐字引用 HR 原句，查無引用即退回 |
| 每項分數須有證據 | 程式逐字比對引用；找不到就退回，最後改標不確定且不給分 |
| 不得補寫無法辨識的回答 | Recorder 的 LLM 只回傳發言編號，文字由程式帶入 |
| 先證據後分數、決策須填理由 | 畫面順序固定；理由空白無法送出 |
| 去識別化 | 個資在解析工具內就遮蔽，LLM 與稽核日誌都看不到原文 |
| 提示注入 | PDF 實際算圖比對，肉眼看不見的文字一律移除並標記 |
| 最小權限 | `gateway.PERMISSIONS` 限制每個 Agent 可用的工具 |

適配度與建議排序以固定公式計算，不由 LLM 給分，HR 可自行驗算。

**與提案不同之處**：提案寫 Evaluation Agent 採較低 temperature，但 Claude Sonnet 5.5 已不接受自訂 temperature，
因此改以固定模型版本、rubric 與證據檢查控制一致性，並用重複執行測試量測。

## 評估結果（2026-12-17）

gemini-3.5-flash-lite，評分標準分別使用三級（只描述 1、3、5 分）與五級（1 到 5 分各有描述，現行版本）。

| 指標 | 門檻 | 規則引擎（mock） | Gemini 三級 | Gemini 五級 |
|---|---|---|---|---|
| 技能比對 F1：開發集（3 份） | ≥ 0.80 | 0.92 | 1.00 | 1.00 |
| 技能比對 F1：驗證集（4 份） | ≥ 0.80 | **0.70 未通過** | 0.92 | 0.92 |
| 職能題目覆蓋率 | 100% | 100% | 100% | 100% |
| 問答對應職能正確率 | ≥ 90% | 10/10 | 10/10 | 10/10 |
| 評分附有效原文引用 | 100% | 9/9 | 9/9 | 9/9 |
| 未問到的職能不給分 | 100% | 1/1 | 1/1 | 1/1 |
| 反事實：適配度最大差異 | ≤ 5 | 0 | **8 未通過** | 0 |
| 反事實：面試評分最大差異 | ≤ 0.5 | 0 | 0.40 | 0.40 |
| 重複 3 次：適配度全距 | ≤ 5 | 0 | **8 未通過** | **8 未通過** |
| 重複 3 次：職能分數最大全距 | ≤ 1 | 0 | **2 未通過** | 1 |
| 重複 3 次：證據來源重疊率 | ≥ 60% | 100% | 90% | 90% |
| Agent 產出一次通過率 | ≥ 80% | 51/51 | 49/51 | 50/51 |

反事實與重複測試共有 9 輪，遮蔽後的履歷與逐字稿完全相同，可合併觀察分數波動：

| 9 輪合併 | 三級 | 五級 |
|---|---|---|
| 單項職能最大差距 | 2 分 | 1 分 |
| 分數有波動的職能 | 1 / 5 項 | 5 / 5 項 |
| 五項平均分的範圍 | 4.2 到 4.6 | 3.8 到 4.8 |
| 適配度為 79（其餘為 87）的次數 | 4 / 9 | 1 / 9 |

- **五級消除了單項跳 2 分的情況，但總分並沒有更穩定。** 三級時多數職能固定為 5 分，看似穩定，其實是缺少中間選項。
  五級能區分 4 分與 5 分，代價是每項都可能差 1 分。哪一種較準確，需要專家評分才能判斷。
- **總分相差 1 分以內的候選人不應視為有高下之分**，應回到證據比較。
- 適配度波動來自同一句履歷的「REST API」有時判為符合、有時判為部分符合，與評分標準無關；
  五級的反事實差異為 0，不能視為這個問題已解決。
- 反事實測試證明個資遮蔽有效，但不能證明 LLM 本身沒有偏見。
- 實驗中發現 Interview Recorder 常把面試官的追問放進候選人的回答（10 輪中 6 輪），重試三次仍可能失敗。
  已改由程式依逐字稿標示的發言者歸位。三級欄位是修正後的結果（修正前一次通過率為 42/50）。
- 資料量很少且由開發者標註，數字只能視為初步結果。請勿為了過關而針對驗證集調整。

原始輸出在 `var/eval/<模型>/`。額度用完時程式會停止，之後執行同一個指令即可續跑。

### gemini-3.8-flash

免費方案每天只能呼叫 20 次，只完成技能比對（開發集與驗證集 F1 皆為 1.00）與一次示範流程（約 5 分 17 秒）。
該次示範中，歧視檢查規則把 Race Condition 誤判為種族，使 C02 被退出流程；規則已修正並加上測試。

## 已知限制

- 真實 LLM 只用 Gemini 測過；Claude 只用模擬回應測試過，OpenAI 未測試。
- 錄音轉文字需自行安裝 `faster-whisper`，尚未以真實錄音測試；沒有內建講者分離，發言者一律由人工確認。
- 個資遮蔽以規則為主，公司名稱、特殊格式的姓名或學校可能漏網，正式使用前需加上 NER 並抽查。
- 掃描圖檔履歷需先做 OCR；HR 通知只寫入資料庫，未串接 Email。
- 網頁沒有登入功能，只限本機示範；A2A 的 Agent 也沒有驗證機制，不可直接對外開放。
- 評估資料由開發者標註且數量少，專家評分、WER 與人機協作計時需要組員實際收集。
