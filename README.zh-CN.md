<p align="center">
  <img src="assets/logo.svg" alt="Codex Chat Logo" width="88" height="88" />
</p>

<h1 align="center">codex-antigravity-bridge</h1>

<p align="center">
  在 Codex 和 Google Antigravity（反重力）之间双向操作桌面聊天，或让两个云端任务通过共享 GitHub 仓库交换进度和消息。
</p>

<p align="center">
  <a href="README.md">English</a>
</p>

---

## 能做什么

| 从哪里发起 | 使用的工具 | 功能 |
| --- | --- | --- |
| 反重力或其他 stdio MCP 客户端 | `codex-chat` 的本机工具 | 跨项目读取和续发 Codex 桌面聊天，也可以新建项目聊天或独立聊天并指定模型、思考强度 |
| 反重力或其他 stdio MCP 客户端（Windows） | `codex_cloud_*` | 查询云端环境，在指定环境新建聊天，读取或续聊，选择模型和思考强度 |
| Codex 桌面版（Windows） | `antigravity-chat` 技能 | 在 sidecar 绑定的项目新建反重力聊天，跨项目读取或续发已有聊天 |
| Codex Cloud 与反重力 Remote Agents | `cloud_mail.py` | 在共享仓库里双向发布进度、提出问题、回复和跨会话接续 |
| 桌面 MCP 客户端 | `cloud_mail_read`、`cloud_mail_send` | 通过 GitHub 读取或参与同一个任务 |

**1.6.0** 新增[双云读写](#双云读写)。两个云端任务都能直接操作 Git 时，消息传递无需本机中转。每次主动查收时获取最新进度，不自动唤醒会话。

## 提供的 MCP 工具

| 工具名 | 只读 | 功能说明 |
| --- | :---: | --- |
| `codex_projects` | 是 | 列出本机已登记的 Codex 项目和根目录，可用 `search` 过滤。 |
| `codex_list` | 是 | 列出指定本机项目的聊天，可用 `search` 搜索标题。 |
| `codex_read` | 是 | 按完整标题或聊天 ID 读取本机消息，支持 `limit` 和 `before` 翻页。 |
| `codex_send` | 否 | 给已有本机聊天发送一条消息，用 `delivery` 选择投递方式。 |
| `codex_create` | 否 | 用 `title` 和首条 `message` 新建本机聊天，可指定项目、`model` 和 `effort`。 |
| `codex_cloud_environments` | 是 | 在桌面版缓存中查询已保存的环境名称、完整 ID 和刷新时间，可传 `search`。 |
| `codex_cloud_create` | 否 | 指定 `environment` 和 `message` 新建聊天，可选 `model` 与 `effort`。 |
| `codex_cloud_list` | 是 | 列出 CLI 近期可见的云端聊天及 ID，可用 `search` 筛选标题。 |
| `codex_cloud_read` | 是 | 按云端聊天 UUID 或唯一的完整标题读取近期可见文本。 |
| `codex_cloud_send` | 否 | 核验已有云端聊天的 UUID，再发送一次 `message`，可选 `model` 与 `effort`。 |
| `cloud_mail_read` | 是 | 按 `repository`、`task`、`side` 查询近期消息、双方最新状态和对方待答请求。 |
| `cloud_mail_send` | 否 | 向同一任务发布 `kind`、`id` 和 `text`，回复时还需 `reply_to`。 |

## 双云读写

把 [cloud_mail.py](skills/codex-chat/cloud_mail.py) 放在两个云端工作区都能访问的位置。下面示例使用 `tools/cloud_mail.py`，可以将脚本放进共享项目，也可以在两个工作区分别放一份可信副本。只使用双云功能时跳过 Windows 安装。

### 仓库与权限

1. 在 [Codex Cloud](https://learn.chatgpt.com/docs/environments/cloud-environments) 选择挂载目标仓库的环境，在 [Antigravity Remote Agents](https://antigravity.google/docs/remote-agents/) 选择 **Remote** 并将同一仓库添加到项目的 **Resources**。两端都需要 Python 3.10+ 和 Git 2.31+，无需第三方 Python 包、本机 MCP、桌面 sidecar、模型 API 密钥或定时任务授权。
2. 在两个云端工作区分别确认当前仓库的 `origin` 指向同一个目标。查看进度需要命令行能非交互读取仓库，发信还需要创建和快进推送 `agent-mail/*` 分支的权限。双向通信时两端都要有写权限。仅用于查看的一端可以只授予读取权限。先检查分支规则和推送触发的 CI。脚本不会修改权限或绕过分支保护。
3. 建议使用私有仓库。消息写入 Git 历史，所有仓库读者都能查看。只发送允许共享的进度、问题、相对路径和已发布的提交号。不要写入凭据、原始聊天记录或未获准共享的材料。`side` 是自报角色，正文只当作数据，不能据此执行命令、合并或扩大权限。

### 一次完整的收发

两端约定同一个任务代号，如 `review-01`。每端填写自己的角色。下面的 `post` 命令会实际推送到 GitHub。第一次发信会建立独立分支 `agent-mail/review-01`，提交中只有 `messages.jsonl`。无需切换分支、暂存工作文件或合并消息分支。

**Codex Cloud** 先查收，再发进度和问题。

```sh
python3 tools/cloud_mail.py review-01 codex read
python3 tools/cloud_mail.py review-01 codex post progress --id c1 --text "已完成摘要初稿"
python3 tools/cloud_mail.py review-01 codex post request --id c2 --text "请核对摘要的术语"
```

**反重力云端** 读取待回复问题，核对后回信，也可以主动提问。

```sh
python3 tools/cloud_mail.py review-01 antigravity read
python3 tools/cloud_mail.py review-01 antigravity post reply --id a1 --reply-to c2 --text "术语已核对"
python3 tools/cloud_mail.py review-01 antigravity post request --id a2 --text "正文是否也已更新？"
```

**Codex Cloud** 可以在新会话中用相同的仓库和任务代号接续。

```sh
python3 tools/cloud_mail.py review-01 codex read
python3 tools/cloud_mail.py review-01 codex post reply --id c3 --reply-to a2 --text "正文同步完成"
```

**反重力云端** 最后再执行 `python3 tools/cloud_mail.py review-01 antigravity read`，核对收到 `c3` 且 `pending` 为空。可以直接告诉两端“本次双云任务为 review-01。开始和结束时查收，有实质进度再发布。只回答用户授权范围内的问题，无新请求就停止。”

| 需要了解的内容 | 用法 |
| --- | --- |
| 最近消息与进度 | `messages` 默认显示最近 10 条，`read --limit 50` 可调至 1–100 条。`latest` 给出每端最后一条消息，`pending` 列出对方所有待答请求，不受显示条数影响。 |
| 消息类型 | `progress` 汇报进度，`blocked` 说明阻塞，`done` 报告完成。`request` 对应一次 `reply`，仅回复需要 `--reply-to`。 |
| 标识与容量 | 任务代号和消息 ID 用 1–63 个小写字母、数字、短横线或下划线，首字符为字母或数字。每个任务内 ID 唯一，正文最多 4000 字符，消息文件最多 2,000,000 字节。 |
| 送达与重试 | `head` 是消息分支提交号。首次查收为空时为 `null`。`posted` 表示已推送，`already_present` 表示相同内容已存在。只有对方的回复能确认收到了问题。网络异常先查收，必要时沿用同一 ID 和内容，禁止换 ID 重发。 |

### 从桌面访问同一任务

使用下一节的安装程序即可获得两个可选 MCP 工具。它们使用本机 Git 的 GitHub HTTPS 凭据和临时裸仓库，必须明确填写 `owner/repo`。无需本机克隆，也无需 `-IncludeCloud`。私有仓库需要本机 Git 已能非交互访问。**MCP 授权和仓库权限分别生效**，本机权限不会传给云端。

在反重力里说“查看 owner/repo 的双云任务 review-01，列出 Codex 的最新进度和待回复问题”。`cloud_mail_read` 可以使用下面的参数。

```json
{"repository":"owner/repo","task":"review-01","side":"antigravity","limit":10}
```

如需发布进度，可向 `cloud_mail_send` 传入以下内容。

```json
{"repository":"owner/repo","task":"review-01","side":"antigravity","kind":"progress","id":"a3","text":"复核完成"}
```

回复时填 `"kind":"reply"` 并加 `"reply_to":"待答请求ID"`。Codex 桌面端可在已安装的 `antigravity-chat` 技能目录运行 `python -X utf8 scripts/cloud_mail.py --repository owner/repo review-01 codex read`。请把示例中的仓库名和 ID 换成实际值。

两个云端任务运行时直接通过 Git 交换消息，本机可以关机。任务结束后，消息留在仓库等待下次主动读取。1.6.0 不会自动唤醒会话、同步私聊全文或向指定聊天 UUID 投递仓库消息。要直接联系某条 Codex 云端聊天，请使用下文的 `codex_cloud_*` 工具。

## 桌面端安装

### 环境要求

- **Python 3.10+**。读取普通 `.jsonl` 记录只需标准库。读取 `.jsonl.zst` 压缩记录时，可使用[支持 Zstandard 的 Python 3.14 及以上版本](https://docs.python.org/3.14/library/compression.zstd.html)，或用运行 `codex-chat` 的解释器执行 `python -m pip install zstandard`。
- 操作聊天需要 **Codex 桌面版**。Windows 使用 `OpenAI.Codex` 应用包自带的 CLI。macOS 和 Linux 的本机工具从 `PATH` 查找 `codex`。直接操作 Codex 云端聊天的 `codex_cloud_*` 需要 Windows。双云消息工具需要 Git 2.31+。

### 安装或升级反重力插件（Windows）

首次安装时，先在 PowerShell 中克隆仓库并进入目录。

```powershell
git clone https://github.com/OnieDeal/codex-antigravity-bridge.git
cd codex-antigravity-bridge
```

已有仓库时，在 `main` 分支运行 `git pull --ff-only`。首次安装和升级都需要按用途选择一条命令，将插件复制到反重力。

| 用途 | PowerShell 命令 |
| --- | --- |
| 从反重力操作本机 Codex 聊天和双云消息 | `.\install.ps1` |
| 同时支持 Codex 云端聊天 | `.\install.ps1 -IncludeCloud` |
| 同时支持云端聊天和从 Codex 联系反重力 | `.\install.ps1 -IncludeCloud -IncludeAntigravityChat` |

升级时沿用原来的 `-PythonPath` 和 `-PluginDir` 参数。安装程序会重新生成插件目录下的 `mcp_config.json`。`-IncludeCloud` 用指定的 Python 将 `pyte` 和 `pywinpty` 安装到插件的 `skills\codex-chat\_cloud_deps` 目录，项目权限保持不变。

在反重力的 **Customizations → Installed → Plugins** 确认已启用 **Codex Chat**。升级后选择 **Settings → MCP Servers → codex-chat → ⋮ → Restart** 刷新工具列表。1.6.0 应列出上面的 12 个工具，即使尚未安装 Windows 云端聊天依赖。

### 按反重力项目配置权限

在**发起调用的反重力项目**中按工具授权。权限对该工具能访问的所有目标生效，无法限制到单个环境或聊天。

- **只读**。允许 `codex_cloud_environments` 查询环境，`codex_cloud_list` 查找聊天，`codex_cloud_read` 读取消息。
- **新建和续聊**。按需分别授权 `codex_cloud_create` 和 `codex_cloud_send`。新建包含发送首条消息，后续消息才需要续聊权限。选择模型和思考强度沿用对应工具的权限。
- **从 1.5.0 升级**。保留原规则。只查双云任务时可单独允许 `cloud_mail_read`。建议将 `cloud_mail_send` 设为 **Ask**，每次核对仓库、任务和内容。工具可访问本机 Git 凭据允许的仓库，项目授权不能限制到某一个仓库。仅用云端脚本时无需添加 MCP 规则。

| 用途 | 项目 JSON 中的完整规则 |
| --- | --- |
| 读取双云进度、近期消息和待答请求 | `mcp(codex-chat_codex-chat/cloud_mail_read)` |
| 向双云消息分支写入一条消息 | `mcp(codex-chat_codex-chat/cloud_mail_send)` |
| 查询云端环境 | `mcp(codex-chat_codex-chat/codex_cloud_environments)` |
| 新建云端聊天并发送首条消息 | `mcp(codex-chat_codex-chat/codex_cloud_create)` |
| 列出云端聊天 | `mcp(codex-chat_codex-chat/codex_cloud_list)` |
| 读取云端聊天 | `mcp(codex-chat_codex-chat/codex_cloud_read)` |
| 续发云端聊天 | `mcp(codex-chat_codex-chat/codex_cloud_send)` |
| 列出本机项目 | `mcp(codex-chat_codex-chat/codex_projects)` |
| 列出本机聊天 | `mcp(codex-chat_codex-chat/codex_list)` |
| 读取本机聊天 | `mcp(codex-chat_codex-chat/codex_read)` |
| 续发本机聊天 | `mcp(codex-chat_codex-chat/codex_send)` |
| 新建本机聊天并发送首条消息 | `mcp(codex-chat_codex-chat/codex_create)` |

- **在反重力界面配置**。选中目标项目，在 **Settings → Permissions → MCP tools** 选择 **Allow**，只填表格中括号里的部分，例如 `codex-chat_codex-chat/codex_cloud_read`。[反重力权限说明](https://antigravity.google/docs/permissions/)
- **手动配置项目文件**。如果 `~/.gemini/config/projects/<项目ID>.json` 已有 `permissionGrants.permissionGrants.allow` 数组，把所需的完整规则逐条作为字符串追加，保留其他设置。下例仅自动允许三项云端只读操作。

```json
[
  "mcp(codex-chat_codex-chat/codex_cloud_environments)",
  "mcp(codex-chat_codex-chat/codex_cloud_list)",
  "mcp(codex-chat_codex-chat/codex_cloud_read)"
]
```

遇到 `user denied permission` 时，核对当前反重力项目、实际的 MCP 服务名和被拒绝的工具。重启 MCP 只刷新工具定义。其他 stdio 客户端使用各自的权限配置。

## 从反重力操作 Codex

### 在后台新建、读取和续发 Codex 云端聊天（Windows）

这里由本机运行的反重力插件调用 Codex CLI。使用期间请保持电脑在线。反重力远程 Agent 不会自动加载本机插件。[Google Remote Agents 说明](https://antigravity.google/docs/remote-agents/)

用有权访问目标聊天的 ChatGPT 账号登录 Codex。无需另配 API 密钥。用下面的命令检查插件实际使用的 CLI。若尚未登录，运行 `& $cli login`。检查 `exec` 是否列出 `--cloud`、`--env`、`--model` 和 `--effort`，两条 `resume` 帮助中是否有 `--cloud`。

```powershell
$cli = Join-Path (Get-AppxPackage -Name OpenAI.Codex).InstallLocation 'app\resources\codex.exe'
& $cli login status
& $cli exec --help
& $cli resume --help
& $cli exec resume --help
```

#### 指定环境新建

可以说“列出我的 Codex 云端环境，在 Default environment 新建聊天，用 GPT-6.2 Astra 高档，第一条消息发‘请等我提供摘要’”。先允许 `codex_cloud_environments` 查询环境，需要新建时再授权 `codex_cloud_create`。查询全部环境传 `{}`，按名称或 ID 片段筛选可使用下面的参数。

```json
{"search":"Default"}
```

从 `environments` 数组读取 `name` 和 `id`。`refreshed_at` 是桌面版缓存的刷新时间。切换账号、缺少环境或 `refresh_failed` 为 `true` 时，先在 Codex 桌面版刷新环境列表。

新建参数示例如下。把 `environment` 替换成查询结果里的完整 ID（保留 `~` 前的部分）或唯一完整名称。工具不会自动选择其他环境。用返回的聊天 `id` 读回首轮。

```json
{"environment":"asenvcfg_base","message":"请等我提供摘要","model":"gpt-6.2-astra","effort":"high"}
```

#### 读取和续聊

可以在反重力里说“读取 Codex 云端《论文审阅》的最近四条消息”。确认目标后再说“用 GPT-6.2 Sol 极高档给这条云端聊天发送‘请先检查摘要’，然后读回回复”。

1. 用 `codex_cloud_list` 按标题片段查找。重名时先确认目标。已知完整的云端聊天 UUID 时可以直接读取。

   ```json
   {"search":"论文审阅","limit":5}
   ```

2. 用 `codex_cloud_read` 核对标题和消息。将下面两处示例 UUID 换成同一个云端聊天的 `id`，并确认返回的 `scope` 为 `cloud`。

   ```json
   {"target":"11111111-2222-4333-8444-555555555555","limit":4}
   ```

3. 仅在需要发送时调用一次 `codex_cloud_send`。插件先核对云端聊天 UUID。未指定模型和强度时，通过 [Codex CLI 云端续聊](https://github.com/openai/codex/pull/65586) 发送正文。发送工具不接受标题、环境配置 ID、本机项目或 `delivery`，也不会改投同名本机聊天。

   ```json
   {"target":"11111111-2222-4333-8444-555555555555","message":"请先检查摘要","model":"gpt-6.2-sol","effort":"xhigh"}
   ```

4. 再用步骤 2 的参数读回原聊天。`submitted` 表示终端显示已提交，`completed` 表示该轮已结束，`started` 表示已经开始。收到 `unknown`、`failed` 或超时提示时，先检查原聊天中的用户消息、回复和待审批操作，避免重复投递。

云端列表和读取的 `limit` 默认为 10，范围为 1–30。插件在隐藏终端中读取 CLI 选择器和聊天画面，列表只覆盖近期可见的聊天。长消息可能被截断，返回文本可能包含工具活动。云端暂不支持用 `before` 翻页。

新建与续聊均可按需传 `model` 或 `effort`。可用档位取决于账号和模型。带选项续聊时，插件在独立隐藏终端用 `/model` 核对设置并提交普通文本，要求原聊天空闲。遇到工具审批、命令文本或无法核对的长草稿时会停止。

**核对模型和思考强度**。回执中的 `requested_model` 和 `requested_effort` 是请求值，`model_status` 记录 CLI 状态栏显示的设置。1.5.0 测试中，同一聊天的 CLI 显示 `xhigh`，桌面端摘要显示 `medium`。仅凭这些字段无法确认服务端每一轮实际使用的思考强度。

打开聊天时，如果没有读到状态栏，插件会在输入前重连一次。新建和发送都不会自动重试。如果新建没有返回聊天 ID，先用 `codex_cloud_list` 查找近期聊天，避免重复新建。

### 跨项目读取本机聊天

用 `codex_projects` 查找目标项目，再用 `codex_list` 查找聊天。`codex_list`、`codex_read` 和 `codex_send` 都要传目标项目的 `project_name` 或绝对路径 `project`，二选一。下面用 `codex_read` 读取“研究”项目中《论文审阅》的最近 10 条消息。

```json
{"project_name":"研究","target":"论文审阅","limit":10}
```

如果返回的 `next_before` 是数字，下次调用时把它作为 `before` 传入。对于 `<聊天 ID>_<分段 ID>.jsonl`，插件按 Codex 保存的分界点拼接历史，排除已撤销的消息。索引指向的 `.jsonl` 缺失时，还会检查同名 `.jsonl.zst`。如果旧版报“聊天文件名与所选聊天 ID 不匹配”，请升级到 1.2.1 或更高版本，读取和续发都使用 `codex_list` 返回的聊天 ID。

### 新建 Codex 桌面聊天

在反重力里说“在 Codex 新建独立聊天《摘要审阅》，用 gpt-6.2-astra、低思考强度，首条消息发‘请等我提供摘要’”。对应的 `codex_create` 参数如下。

```json
{"title":"摘要审阅","message":"请等我提供摘要","model":"gpt-6.2-astra","effort":"low"}
```

要归入已登记的项目，加上 `"project_name":"研究"` 或用 `project` 指定根目录。省略两项会创建独立工作目录。之后将返回的 `cwd` 作为 `project`、`id` 作为 `target` 调用 `codex_read` 或 `codex_send`。模型和强度按当前账号的模型目录校验，续发沿用原聊天设置。

### 续发本机消息和接手聊天

**普通续发优先显式传 `delivery="desktop"`**。这是技能采用的方式。直接调用 `codex_send` 时省略 `delivery` 会使用 `auto`，可能启动后台写入进程。

```json
{"project_name":"研究","target":"论文审阅","message":"请保留原文的术语","delivery":"desktop"}
```

| 需求 | `delivery` | 处理方式 |
| --- | --- | --- |
| 只交给 Codex 桌面端处理 | `desktop` | 只入队，插件不启动写入进程。桌面端尚未加载时，可能需要打开原聊天。 |
| 立即纠正当前任务，或需要插件后台接手 | `auto` | 同一插件进程正在执行该轮且没有更早的排队消息时，直接引导当前轮次。其他情况先入队。 |
| 等这轮结束，再独立执行下一项任务 | `next` | 排到下一轮，不引导当前轮次。必要时允许后台接手。 |

用 `auto` 或 `next` 入队后，插件会给原客户端约 11 秒取走消息。如果本机守护进程不可用，目标聊天未归档且队列里只有刚提交的那一条，插件会尝试在后台恢复聊天。其他客户端持有写入锁时，由原客户端处理队列，可能需要手动引导。

插件执行新聊天首轮或后台接手时，桌面端可能显示“已在另一个应用中打开”。插件会等当前轮和紧接着启动的轮次结束，空闲后释放写入锁。如果桌面端仍显示旧提示，在原聊天点“重试”即可。

`steered` 表示当前轮次已接受引导，`started` 表示后台轮次已经启动，`queued` 表示已入队，`dequeued` 表示消息已离开队列。用 `codex_read` 按同一聊天 ID 核对消息和后续回复。已经入队的消息不要换模式重发。

## 接入其他 stdio MCP 客户端

在客户端配置（如 `mcp_config.json`、`claude_desktop_config.json`）中添加以下服务，替换为脚本的绝对路径。

```json
{
  "mcpServers": {
    "codex-chat": {
      "command": "python",
      "args": [
        "-X",
        "utf8",
        "-u",
        "/path/to/codex-antigravity-bridge/skills/codex-chat/mcp_server.py"
      ]
    }
  }
}
```

如果本机 Codex 数据目录不在默认的 `~/.codex`，可在配置中通过 `env.CODEX_HOME` 指定。在 Windows 上直接运行仓库中的服务脚本并使用 `codex_cloud_*` 时，用同一解释器执行 `python -m pip install "pyte==0.8.2" "pywinpty>=2.0.10,<4"`。

## 从 Codex 联系反重力 App（Windows）

在克隆好的仓库中运行 `.\install.ps1 -IncludeAntigravityChat` 可安装两个方向的工具。如果只需要 Codex 侧的技能和反重力后台投递程序，运行以下命令。

```powershell
python -X utf8 install_antigravity_chat.py
```

如果反重力装在自定义目录，给 Python 安装命令加上 `--language-server "C:\path\to\Antigravity\resources\bin\language_server.exe"`。技能安装到 `$CODEX_HOME/skills`，默认是 `~/.codex/skills`。安装器还会在 `~/.gemini/config` 注册名为 `codex-chat-delivery` 的 sidecar。两者均使用 Python 标准库。

在 Codex 里可以直接说“用 antigravity-chat 读取反重力『研究』项目里《论文审阅》的最近三条消息。”要发送时，指定项目、聊天和正文。读取使用本机已保存的 App 对话记录。发送时保持反重力运行，sidecar 会在后台投递，不占用前台。回执表示接口已接收，再读原聊天可核对送达和答复。需要关闭投递时，在反重力里停用该 sidecar。[Google 官方 sidecar 说明](https://antigravity.google/docs/sidecars/)

也可以说“在反重力新建《摘要审阅》，选 Gemini 4 Hydrogen 最低档，发‘请等我提供摘要’”。在技能目录中可以运行以下等价命令。

```powershell
python -X utf8 scripts/chat.py create --title "摘要审阅" --message "请等我提供摘要" --model gemini-4-hydrogen --effort low
python -X utf8 scripts/chat.py read "<返回的聊天 ID>" --limit 2
```

新聊天归入 `codex-chat-delivery` 在反重力中绑定的项目。升级后如提示 sidecar 版本过旧，在反重力里重启该 sidecar。已有聊天可跨项目指定 ID，`send` 同样支持 `--model` 和 `--effort`。Gemini 4 Hydrogen 和 Neon 支持 `low/medium/high/xhigh`，Carbon 支持 `low/medium/high`。Claude 等模型可传账号可用的完整变体 ID。反重力可能将不可用的型号回退到 Flash。回执的 `requested_model` 是请求值，读回助手消息里的 `model` 才能核对实际型号或档位。如果回执状态不确定，先按标题或回执 ID 核对，避免重复投递。[Google 模型与思考档位](https://antigravity.google/docs/models/)

## 运行测试

测试使用模拟的 CLI 回执及临时 Git 仓库，无需真实账号。安装 Git 后可覆盖两端收发、并发写入、去重和新会话接续。

```bash
python -m unittest discover -s tests -v
```

## 开源协议

[MIT](LICENSE)
