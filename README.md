# ConsensusCanvas

**A multi-agent decision-support prototype that simulates a business review committee.**

ConsensusCanvas models the way a real project-approval meeting works: several specialized AI agents — a **Forecaster**, a **Risk Officer**, and a **Data Officer** — debate the same business problem from their own perspectives, while a **Chair** agent synthesizes the disagreement into a single set of actionable recommendations. The frontend visualizes how each conclusion connects to its supporting evidence, so the reasoning behind every recommendation stays transparent.

The goal is to show how structured, role-based deliberation produces better decisions than a single model answering alone — the same principle a human business analyst applies when reconciling competing stakeholder views.

## Features

- **Role-based multi-agent reasoning** — each agent operates under distinct prompt constraints to surface forecasting, risk, and data perspectives independently.
- **Chair synthesis** — a coordinating agent resolves conflicts between roles into a structured final recommendation.
- **Evidence graph** — the React Flow canvas renders consensus and the relationships between conclusions and their supporting evidence.
- **Orchestrated conversation flow** — LangGraph manages multi-turn dialogue between agents on the backend.

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, React Flow, Dagre |
| Backend | Python 3, FastAPI, Uvicorn, LangGraph, LangChain, DeepSeek (OpenAI-compatible API) |

## Requirements

- Node.js 18+ (LTS recommended)
- Python 3.11+

## Quick Start

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your DEEPSEEK_API_KEY
```

Run the server (default port `8000`; change `PORT` if it is in use):

```bash
chmod +x start_dev.sh
PORT=8000 ./start_dev.sh
# or: uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Health check: `GET http://localhost:8000/api/health`
Chat API: `POST http://localhost:8000/api/chat`

### 2. Frontend

From the **project root**:

```bash
npm install
cp .env.example .env.local
# If the backend is not on port 8000, set VITE_API_BASE accordingly
npm run dev
```

The dev server runs on the port Vite reports (commonly `5173`).

### 3. Build the frontend

```bash
npm run build
npm run preview   # Preview the production build
```

## Project Structure (summary)

```
├── src/                 # React frontend (chat, canvas, conclusion panel)
├── backend/             # FastAPI app and LangGraph flow
│   ├── main.py          # API, conclusion schema, response assembly
│   ├── graph.py         # Multi-turn role graph and prompts
│   └── debug_log.py     # Logging and trace helpers
├── .env.example         # Frontend API base URL example
└── backend/.env.example # Backend keys, timeouts, and other settings
```

## Security Notes

- **Never** commit `backend/.env`, the root `.env.local`, or any file containing API keys.
- These files are already excluded via `.gitignore`; only `*.example` files are kept for copying.

## License

Unless otherwise noted, refer to the license terms set by the project maintainer in this repository.

---

# 中文版（繁體）

以多角色 LLM 協作模擬「預言家 / 風險官 / 數據官 / 主席」的立項論證流程，前端以 **React Flow** 呈現共識與證據關係，後端以 **FastAPI + LangGraph** 編排對話與結論。

## 技術棧

| 層級 | 技術 |
| --- | --- |
| 前端 | React 18、TypeScript、Vite、Tailwind CSS、React Flow、Dagre |
| 後端 | Python 3、FastAPI、Uvicorn、LangGraph、LangChain、DeepSeek（OpenAI 相容 API） |

## 環境需求

- Node.js 18+（建議 LTS）
- Python 3.11+

## 快速開始

### 1. 後端

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# 編輯 .env，填入 DEEPSEEK_API_KEY
```

啟動（預設埠 `8000`，若占用可改 `PORT`）：

```bash
chmod +x start_dev.sh
PORT=8000 ./start_dev.sh
# 或：uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

健康檢查：`GET http://localhost:8000/api/health`
對話 API：`POST http://localhost:8000/api/chat`

### 2. 前端

在**專案根目錄**：

```bash
npm install
cp .env.example .env.local
# 若後端非 8000，請將 VITE_API_BASE 改為對應位址
npm run dev
```

瀏覽器開發伺服器預設為 Vite 提示的埠（常見為 `5173`）。

### 3. 建置前端

```bash
npm run build
npm run preview   # 預覽 production 建置
```

## 專案結構（摘要）

```
├── src/                 # React 前端（聊天、畫布、結論面板）
├── backend/             # FastAPI 應用與 LangGraph 流程
│   ├── main.py          # API、結論結構與回應組裝
│   ├── graph.py         # 多輪角色圖與提示詞
│   └── debug_log.py     # 日誌與 trace 輔助
├── .env.example         # 前端 API 基底網址範例
└── backend/.env.example # 後端金鑰與逾時等設定範例
```

## 安全注意事項

- **切勿**將 `backend/.env`、根目錄 `.env.local` 或任何含 API 金鑰的檔案提交至版本庫。
- 本倉庫已透過 `.gitignore` 排除上述檔案；僅保留 `*.example` 供複製使用。

## 授權

若未另行標示，請以專案維護者於本倉庫設定的授權條款為準。
