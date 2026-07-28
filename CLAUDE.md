# 小灵通问答agent

## 环境

**必须使用 conda 环境 `sweeper311`**，系统 Python 3.13 缺少 `pkg_resources` 会导致 Milvus 不可用。

```bash
source D:/anaconda/etc/profile.d/conda.sh && conda activate sweeper311
```

- Python: 3.11.15 (`/d/anaconda/envs/sweeper311/python`)
- pip: `/d/anaconda/envs/sweeper311/Scripts/pip`

## 启动服务

### 后端

```bash
source D:/anaconda/etc/profile.d/conda.sh && conda activate sweeper311 && uvicorn api.main:app --host 127.0.0.1 --port 8000
```

### 前端

```bash
cd frontend && npm run dev
```

## 端口

| 服务 | 地址 |
|------|------|
| 后端 API | `http://127.0.0.1:8000` |
| 前端 Dev | `http://127.0.0.1:5174` |

## 技术栈

- 后端: FastAPI + SQLAlchemy + PostgreSQL + Milvus + Redis
- 前端: React 18 + Vite
- LLM: OpenAI 兼容 API（DashScope / DeepSeek）
- 数据库: PostgreSQL `192.168.150.101:5433`
- Milvus: `http://192.168.150.101:19530`
