# DeerFlow 通用 Agent

基于 Python 3.12、FastAPI 和 DeerFlow v2.2.0。向 `POST /chat` 发送一条消息，DeerFlow 会把可用工具交给配置的模型，执行模型请求的工具，再将结果送回模型生成答复。当前启用了会话工作目录内的文本读写、目录浏览和文件修改，适合问答、整理材料、生成文稿。模型需要支持 OpenAI Chat Completions、流式响应和工具调用。

## 云服务器部署

将本目录复制到装有 Docker Engine 和 Compose v2 或更新版本的 Linux 服务器，在项目目录执行以下命令。首次构建需要能访问 Docker Hub、Debian 软件源、GitHub 和 PyPI。

```bash
umask 077
cp -n .env.example .env
openssl rand -hex 32
vi .env
```

| 变量 | 填写内容 |
| --- | --- |
| `MODEL_BASE_URL` | 模型网关的 API 前缀。例如完整接口为 `https://llm.example.com/api/v1/chat/completions`，此处填 `https://llm.example.com/api/v1` |
| `MODEL_NAME` | 网关接受的模型 ID，包括网关要求的前缀或部署名 |
| `MODEL_API_KEY` | Agent 向模型网关发送的 Bearer 密钥。上游允许免鉴权时可以填 `local` |
| `AGENT_API_TOKEN` | 业务方调用本 Agent 的 Bearer 令牌，可填上一步生成的随机值 |
| `AGENT_PORT` | 宿主机端口，默认 `8000` |

如果模型也部署在这台服务器上，容器通过 `http://host.docker.internal:模型端口/v1` 访问宿主机。模型服务需要监听 Docker 网桥能访问的地址。如果模型位于同一 Docker 网络，也可以使用模型服务名和容器端口。

```bash
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8000/healthz
```

健康检查返回 `{"status":"ok"}` 表示 Agent 服务已启动。接下来的对话请求会验证模型地址、密钥、模型名和工具协议。改过 `AGENT_PORT` 时，请同步替换示例里的宿主机端口。

默认只监听服务器回环地址。本地电脑可以通过 SSH 转发访问，在另一个终端打开 `http://127.0.0.1:8000/docs`，点 **Authorize** 填入 `AGENT_API_TOKEN`，即可调试接口。

```bash
ssh -N -L 8000:127.0.0.1:8000 用户名@云服务器
```

## 发消息与继续会话

在服务器或已打开 SSH 转发的电脑上运行。两次请求使用同一个 `thread_id`，示例会先写文件，再读取它。

```bash
read -rsp 'Agent 访问令牌: ' AGENT_API_TOKEN
echo
curl -sS http://127.0.0.1:8000/chat \
  -H "Authorization: Bearer $AGENT_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"thread_id":"meeting-demo","message":"请把周五下午三点开项目会写入工作目录的 meeting.txt，完成后告诉我。"}'

curl -sS http://127.0.0.1:8000/chat \
  -H "Authorization: Bearer $AGENT_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"thread_id":"meeting-demo","message":"读取刚才的 meeting.txt，告诉我开会时间。"}'
```

响应示例为 `{"thread_id":"meeting-demo","reply":"周五下午三点。"}`。首次请求也可以只传 `message`，服务会生成并返回会话 ID。继续传回该 ID 即可追问或回答 Agent 发出的澄清问题。

| 状态码 | 如何处理 |
| --- | --- |
| `401` | 检查调用 Agent 时携带的 `AGENT_API_TOKEN` |
| `422` | 检查消息是否为空。自定义会话 ID 允许 1 至 64 个英文字母、数字、下划线或连字符 |
| `429` | 当前实例在处理另一条消息，按 `Retry-After` 提示稍后重试 |
| `502` / `504` | 查看 `docker compose logs --tail 100 agent`，核对模型配置、网络、响应超时和工具调用支持 |

## 运行与维护

- **切换模型**。编辑 `.env` 后执行 `docker compose up -d`。切换同协议的模型无需重建镜像。工具清单和模型适配器在 `config.yaml` 中，修改后执行 `docker compose restart agent`。
- **会话保存**。SQLite 数据库和会话文件保存在 `agent-data` 命名卷，容器内路径为 `/app/.deer-flow`。普通 `docker compose down` 会保留该卷，`down -v` 会删除数据。
- **访问范围**。本服务面向单个可信调用方，所有持有令牌的客户端共享同一身份。默认单进程、一次处理一条消息。Agent 以容器内普通用户运行，宿主机 Bash 执行已关闭。

## Python 本地开发

Linux 下准备 Python 3.12、uv、curl、C 编译器和 Python 开发头文件。从项目根目录执行以下命令，`.env` 沿用上面的配置。

```bash
sh scripts/install-runtime.sh
.venv/bin/uvicorn agent_service:app --env-file .env --host 127.0.0.1 --port 8000
```

本地运行时，数据库和工作文件保存在项目的 `.deer-flow/`。若开发机设置了 `ALL_PROXY=socks://...` 并出现 `Unknown scheme for proxy URL`，可针对该启动命令清除这项代理变量。云端 Compose 默认仅向容器传入表中的模型参数与访问令牌。

Python 入口在 `agent_service.py`。安装脚本校验官方发布包的 SHA-256 并使用该版本的 `backend/uv.lock` 安装依赖。[DeerFlow v2.2.0](https://github.com/bytedance/deer-flow/releases/tag/v2.2.0) · [官方模型配置示例](https://github.com/bytedance/deer-flow/blob/v2.2.0/config.example.yaml)
