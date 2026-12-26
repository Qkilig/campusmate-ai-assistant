# CampusMate 校园智能助手

> 《大模型与智能体应用开发》第四阶段项目 · 第十二组
>
> 基于**火山方舟大模型 + RAG 检索增强 + 工具调用 Agent** 的校园知识问答系统

CampusMate 是一个可直接在本机运行的校园智能助手：它接入火山方舟 `deepseek-v4-1-flash-economy-261017` 大模型，内置明德大学校园知识库（图书馆、教务、奖学金、宿舍报修、就业、社团、网络、校医院），每次回答都会展示真实检索到的参考片段，并支持模型自主调用 6 个工具完成计算、查天气、记笔记、联网搜索等任务。

---

## 一、功能与考核项对照

| 考核要求 | 本项目实现 |
|---|---|
| 选题（A—D 任选 1 个） | **D. 带工具调用的智能体应用**（校园服务领域，同时覆盖 A 垂直知识库问答） |
| 大模型调用 + 提示词模板 | 火山方舟 Responses API，`app/prompts.py` 中系统提示词与 RAG 上下文模板 |
| 多轮对话（≥3 轮） | 服务端按会话保留最近 3 轮 user/assistant 上下文（可配置） |
| 配置与密钥分离 | 全部配置来自 `.env`，仓库仅提交 `.env.example`，代码零硬编码密钥 |
| 知识库 ≥5 篇文档 | `data/knowledge_base/` 内置 8 篇校园文档（实测 51 个切片，启动自动入库） |
| RAG 完整链路 | 导入 → 解析 → 切分 → Embedding → FAISS 写入 → Top-4 检索 → 上下文拼装 → LLM 回答 |
| 参考片段可展示 | 前端每条回答下方展示「参考片段」卡片（来源文件名 + 相似度 + 摘要），后端同时写日志 |
| ≥5 个测试问题（含拒答） | 见下方[测试问题](#五测试问题)与 `scripts/run_eval.py`；知识库无答案时明确声明「未找到依据」 |
| Agent 能力（≥5 个工具） | 6 个自定义工具 + 方舟内置 `web_search`，由模型通过 Function Calling 自主决策；支持一条指令多步执行（`web_search` 需在方舟控制台开通联网插件，未开通时保持开关关闭即可） |
| 工程模块 ≥4 | 用户对话、知识库管理、RAG 检索问答（含参考片段）、部署运行、Agent 工具调用日志 |
| 可演示部署 | 本机 `uvicorn` 一键启动，浏览器访问 `http://localhost:8000` |
| 加分项 | RAG + 工具调用 Agent 结合；上传新文档即时入库后直接问答 |

## 二、系统架构

```mermaid
flowchart LR
    U[用户浏览器<br>单页前端] -->|POST /api/chat SSE| API[FastAPI 服务]
    U -->|上传/删除/重建| KBAPI[知识库管理 API]
    API --> RAG[RAG 检索<br>Top-K=4]
    RAG --> EMB[bge-small-zh<br>本地 Embedding]
    RAG --> VS[(FAISS 向量库<br>chunks.json 元数据)]
    API --> AGENT[Agent 工具循环<br>Function Calling]
    AGENT --> TOOLS[6 个工具<br>检索/计算/时间/天气/笔记]
    AGENT --> ARK[火山方舟 Responses API<br>deepseek-v4-1-flash-economy]
    ARK -->|SSE 流式回答| API
    KBAPI --> LOADER[文档解析<br>txt/md/pdf/docx]
    LOADER --> VS
```

**一次问答的流程：**

1. 用户发送问题 → 服务端先对问题做 **RAG 预检索**（Top-4，余弦相似度）；
2. 把「问题 + 参考片段 + 回答规则」按提示词模板拼装，连同最近 3 轮历史发给模型；
3. 模型如需计算、查天气、记笔记等，会返回 `function_call`，服务端执行后回填结果继续推理（最多 5 轮）；
4. 模型输出最终回答，SSE 流式推送到前端；
5. 前端同时展示参考片段与工具调用时间线，日志记录检索来源与工具参数。

> 说明：Agent 工具中的「联网搜索」调用的是火山方舟内置 `web_search`，属需单独开通的插件；默认关闭，未开通时保持关闭不影响其他演示环节。

**核心目录：**

```
app/
├── main.py                  # FastAPI 入口，启动时自动检查/建立索引
├── config.py                # .env 配置
├── prompts.py               # 系统提示词 + RAG 上下文模板
├── llm/ark_client.py        # 火山方舟 Responses API 客户端（SSE + 工具调用）
├── rag/
│   ├── loader.py            # txt / md / pdf / docx 解析
│   ├── chunker.py           # 中文友好切分（250 字/块，40 字重叠）
│   ├── embedder.py          # bge-small-zh-v1.5 本地向量化
│   └── store.py             # FAISS 持久化索引 + 检索（numpy 降级）
├── agent/tools.py           # 6 个工具定义与执行器
├── services/
│   ├── kb_service.py        # 知识库导入/删除/重建
│   └── chat_service.py      # 会话管理 + RAG + Agent 编排
└── api/routes.py            # /api/chat（SSE）、/api/documents 等
static/                      # 前端单页（无构建、无 CDN 依赖）
data/knowledge_base/         # 8 篇校园知识库文档
scripts/                     # 入库脚本、检索自测脚本
```

## 三、快速开始（本机）

环境要求：Python 3.10+（推荐 3.13）、可访问火山方舟接口的网络。

```powershell
# 1. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 2. 安装依赖（首次含 PyTorch/faiss，约需几分钟）
pip install -r requirements.txt

# 3. 配置密钥：复制模板并填写 ARK_API_KEY
copy .env.example .env
notepad .env

# 4. 建立向量索引（首次会下载 bge-small-zh 模型，约 100MB）
python scripts/ingest.py

# 5. 启动服务
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
# 或直接双击 run.bat
```

打开 <http://localhost:8000> 即可使用；接口文档见 <http://localhost:8000/docs>。

> macOS / Linux 将第 1、3 步替换为 `source .venv/bin/activate`、`cp .env.example .env`。

### 配置说明（.env）

| 变量 | 说明 | 默认值 |
|---|---|---|
| `ARK_API_KEY` | 火山方舟 API Key（**不要提交到仓库**） | 无 |
| `ARK_BASE_URL` | 方舟接口地址 | `https://ark.cn-beijing.volces.com/api/v3` |
| `ARK_MODEL` | 模型 / 推理接入点 ID | `deepseek-v4-1-flash-economy-261017` |
| `EMBED_MODEL` | 本地 Embedding 模型 | `BAAI/bge-small-zh-v1.5` |
| `EMBED_BATCH_SIZE` | 入库编码批大小（2G 内存建议 8） | `32` |
| `HF_ENDPOINT` | HuggingFace 镜像（模型下载失败时调整） | `https://hf-mirror.com` |
| `TOP_K` | 检索返回片段数（≥3） | `4` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 切片长度 / 重叠 | `250` / `40` |
| `HISTORY_ROUNDS` | 多轮上下文保留轮数 | `3` |
| `MAX_TOOL_ROUNDS` | Agent 工具调用最大轮数 | `5` |
| `HOST` / `PORT` | 服务监听地址 / 端口 | `0.0.0.0` / `8000` |

## 四、运行与验证

启动后浏览器打开 <http://localhost:8000>，运行日志同时输出到控制台与 `logs/app.log`。

```powershell
# 启动（三种方式任选其一）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
python -m app.main          # 读取 .env 中的 HOST / PORT
run.bat                     # 双击运行
```

```powershell
# 另开一个终端检查服务状态
curl.exe http://localhost:8000/api/health
```

返回 `"status": "ok"`、`"documents": 8`、`"chunks": 51` 表示知识库已就绪；接口文档见 <http://localhost:8000/docs>。

## 五、测试问题

| # | 问题 | 预期结果 |
|---|---|---|
| 1 | 图书馆周六开放到几点？ | 命中《图书馆服务》，回答 9:00—21:00 |
| 2 | 国家奖学金的申请条件和金额？ | 命中《奖学金与助学金》，8000 元/年 + 前 10% 等条件 |
| 3 | 宿舍空调坏了怎么报修？ | 命中《宿舍与后勤报修》，公众号/电话 + 24 小时上门 |
| 4 | 补考和重修有什么规定？ | 命中《教务与选课》，补考第 2 周、60 分、80 元/学分 |
| 5 | 学校游泳馆年卡多少钱？ | 知识库无价格信息 → 明确声明「知识库中未找到依据」 |

运行 `python scripts/run_eval.py` 可自动检查 5 个问题的检索命中与来源文件。前端首页也内置了这 5 个快捷问题按钮，方便演示。

## 六、API 一览

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/chat` | SSE 流式对话，事件：`references` / `delta` / `tool_call` / `tool_result` / `done` / `error` |
| `GET` | `/api/health` | 服务状态、模型、文档数、切片数、向量库类型 |
| `GET` | `/api/tools` | Agent 工具列表 |
| `GET` | `/api/documents` | 知识库文档与切片统计 |
| `POST` | `/api/documents/upload` | 上传 txt/md/pdf/docx，解析后**即时入库** |
| `DELETE` | `/api/documents/{doc_id}` | 删除文档切片 |
| `POST` | `/api/documents/rebuild` | 重建索引（内置 + 上传文档） |
| `POST` | `/api/sessions/{session_id}/reset` | 重置会话上下文 |

## 七、部署方式说明

考核要求是「本机 localhost、Docker、云主机或扣子/Dify 发布，任选其一」，本项目选择**本机 localhost 部署**：

- 启动命令见第三节，服务监听 `0.0.0.0:8000`，浏览器访问 `http://localhost:8000` 即可；
- 前端页面、API、RAG 检索、Agent 工具全部在同一进程内，不需要数据库或额外中间件；
- 演示视频中当场执行启动命令并跑通主流程，即满足“可访问部署”要求。

> 如后续需要外网访问，可自行用 Nginx 反向代理或内网穿透，本项目代码无需改动。

### 安全提醒

- 真实 `ARK_API_KEY` 只放在本机 `.env`，不要写进代码、截图或录屏画面。
- 若密钥曾出现在聊天记录或公开场合，请在火山方舟控制台**轮换密钥**。
- `.env` 已被 `.gitignore` 忽略，仓库只提交 `.env.example`。

## 八、常见问题

| 问题 | 解决方式 |
|---|---|
| 首次启动很慢 | 正在下载 bge-small-zh 模型（约 100MB），请耐心等待；日志可在 `logs/app.log` 查看 |
| 模型下载失败 | 确认 `HF_ENDPOINT=https://hf-mirror.com` 可访问，或手动下载模型后把 `EMBED_MODEL` 改为本地目录 |
| `faiss` 安装失败 | 项目会自动降级为 numpy 余弦检索，`/api/health` 中 `faiss=false`；不影响功能 |
| 端口被占用 | 改用 `python -m app.main` 启动（会读取 `.env` 的 `HOST`/`PORT`），或命令行加 `--port 8001` |
| 回答提示未配置 Key | 检查 `.env` 中 `ARK_API_KEY` 是否填写、服务是否重启 |
| 上传后检索不到 | 确认上传成功（侧栏文档列表出现该文件），切片数增加后再提问 |
| 天气工具报错 | wttr.in 偶尔不可用，属外部服务限制，不影响其他工具 |
| 开启联网后报「未开通插件」 | 火山方舟「联网搜索」是需单独开通的插件（错误码 `ToolNotOpen`）。保持前端开关关闭即可，其余 6 个工具与 RAG 问答不受影响；如需联网，到方舟控制台开通后重试 |

## 九、提交材料清单

**Word 文档（提交给老师，均在 `docs/` 下）：**

- [x] `docs/CampusMate应用部署与演示说明.docx`（架构图、部署步骤、演示流程、验收对照，3 页）
- [x] `docs/CampusMate组员分工.docx`（姓名 + 学号 + 工作内容，1 页）
- [x] `docs/CampusMate项目README.docx`（启动与部署、测试问题、API、常见问题，6 页）

**项目代码：**

- [x] 完整可运行项目代码（含 `requirements.txt`、`.env.example`、`README.md`）

**待完成：**

- [ ] 讲解视频（3—5 分钟，演示核心流程、架构、RAG/Agent 设计与部署方式）
- [ ] 按格式提交到钉钉群《第四阶段项目》文件夹

## 十、组员名单（第十二组）

| 姓名 | 角色 |
|---|---|
| 乔惠斌 | 组长 |
| 李思颖 | 组员 |
| 王鑫 | 组员 |
| 贾鹏飞 | 组员 |
| 王文娟 | 组员 |
| 张烨 | 组员 |

具体分工见 [docs/组员分工.md](docs/组员分工.md)。
