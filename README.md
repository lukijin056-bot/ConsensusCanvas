# ConsensusCanvas（鼎點 · 商業立項推演沙盤）

以多角色 LLM 協作模擬「預言家 / 風險官 / 數據官 / 主席」的立項論證流程，前端以 **React Flow** 呈現共識與證據關係，後端以 **FastAPI + LangGraph** 編排對話與結論。

## 技術棧

| 層級 | 技術 |
|------|------|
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

---

Repository: [lukijin056-bot/ConsensusCanvas](https://github.com/lukijin056-bot/ConsensusCanvas)
