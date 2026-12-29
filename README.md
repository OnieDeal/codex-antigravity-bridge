<p align="center">
  <img src="assets/logo.svg" alt="Codex Chat Logo" width="88" height="88" />
</p>

<h1 align="center">codex-antigravity-bridge</h1>

<p align="center">
  Create, read and continue chats between OpenAI Codex Desktop and Google Antigravity in the background. On Windows, start and continue Codex Cloud chats from Antigravity too.
</p>

<p align="center">
  <a href="README.zh-CN.md">简体中文</a>
</p>

---

## What you can do

| Start in | Use | Target |
| --- | --- | --- |
| Antigravity or another stdio MCP client | Local `codex-chat` tools | Read and continue Codex Desktop chats across projects, or start a project or standalone chat with a model and reasoning effort |
| Antigravity or another stdio MCP client on Windows | `codex_cloud_*` | Choose a cloud environment, create, read and continue chats with optional model and reasoning effort |
| Codex Desktop on Windows | `antigravity-chat` skill | Start an Antigravity chat in the sidecar's project, or read and continue chats across projects |

**1.5.0** adds cloud environment selection and model and reasoning controls for new and existing cloud chats. The skill explicitly requests `delivery="desktop"` for routine local messages so Codex Desktop retains control. Both directions work in the background without taking over your mouse or keyboard.

## Exposed MCP tools

| Tool | Read-only | Description |
| --- | :---: | --- |
| `codex_projects` | Yes | List registered local Codex projects and root paths. Filter with `search`. |
| `codex_list` | Yes | List chats in a local project. Filter titles with `search`. |
| `codex_read` | Yes | Read local messages by exact title or chat ID. Page back with `limit` and `before`. |
| `codex_send` | No | Send a local follow-up once. Use `delivery` to choose how to deliver it. |
| `codex_create` | No | Create a local chat with `title` and first `message`. Accepts one optional project selector, `model` and `effort`. |
| `codex_cloud_environments` | Yes | Query the Desktop environment cache for names, full IDs and refresh time. Optional `search`. |
| `codex_cloud_create` | No | Start a cloud chat with `environment` and `message`. Optional `model` and `effort`. |
| `codex_cloud_list` | Yes | List recent Codex Cloud chats and IDs visible in the CLI picker. Filter titles with `search`. |
| `codex_cloud_read` | Yes | Read recent visible text by cloud chat UUID or a unique exact title. |
| `codex_cloud_send` | No | Verify an existing cloud chat UUID and send one `message` with optional `model` and `effort`. |

## Quick start

### Prerequisites

- **Python 3.10+** with the standard library for ordinary `.jsonl` logs. For compressed `.jsonl.zst` logs, use [Python 3.14+ with Zstandard support](https://docs.python.org/3.14/library/compression.zstd.html) or run `python -m pip install zstandard` with the interpreter that runs `codex-chat`.
- **Codex Desktop**. On Windows the plugin uses the CLI bundled with the `OpenAI.Codex` app package. The local tools look for `codex` on `PATH` on macOS and Linux. Cloud tools currently require Windows.

### Install or upgrade the Antigravity plugin on Windows

For a fresh installation, clone the repository in PowerShell and enter its directory.

```powershell
git clone https://github.com/OnieDeal/codex-antigravity-bridge.git
cd codex-antigravity-bridge
```

For an existing checkout, run `git pull --ff-only` on `main`. For both new installations and upgrades, choose one command to copy the plugin into Antigravity.

| What you need | PowerShell command |
| --- | --- |
| Local Codex chats from Antigravity | `.\install.ps1` |
| Local and cloud Codex chats from Antigravity | `.\install.ps1 -IncludeCloud` |
| Local and cloud chats, plus Antigravity access from Codex | `.\install.ps1 -IncludeCloud -IncludeAntigravityChat` |

Repeat any custom `-PythonPath` and `-PluginDir` arguments when upgrading. The installer regenerates the plugin's `mcp_config.json`. `-IncludeCloud` uses the selected Python interpreter to install `pyte` and `pywinpty` into `skills\codex-chat\_cloud_deps` inside the plugin directory. Project permissions stay unchanged.

Find and enable **Codex Chat** under **Customizations → Installed → Plugins**. After an upgrade, use **Settings → MCP Servers → codex-chat → ⋮ → Restart** to refresh the tools. Version 1.5.0 lists all ten tools even if you have yet to install the cloud dependencies.

### Configure permissions per Antigravity project

Set permissions in **the Antigravity project making the call**. A tool grant covers all targets available to that tool. It cannot be scoped to a single environment or chat.

- **Read-only access**. Allow `codex_cloud_environments` for environment lookup, `codex_cloud_list` for chat discovery and `codex_cloud_read` for messages.
- **Creation and follow-ups**. Grant `codex_cloud_create` and `codex_cloud_send` independently. Creation includes the first message. Later messages require the send permission. Model and effort selection use the same permissions as the corresponding action.
- **Upgrading from 1.4.0**. Keep existing rules and add environment lookup and creation as needed. Set `codex_cloud_create` and `codex_cloud_send` to **Ask** to confirm each write.

| Action | Full rule for the project JSON file |
| --- | --- |
| List cloud environments | `mcp(codex-chat_codex-chat/codex_cloud_environments)` |
| Start a cloud chat and send its first message | `mcp(codex-chat_codex-chat/codex_cloud_create)` |
| List cloud chats | `mcp(codex-chat_codex-chat/codex_cloud_list)` |
| Read a cloud chat | `mcp(codex-chat_codex-chat/codex_cloud_read)` |
| Continue a cloud chat | `mcp(codex-chat_codex-chat/codex_cloud_send)` |
| List local projects | `mcp(codex-chat_codex-chat/codex_projects)` |
| List local chats | `mcp(codex-chat_codex-chat/codex_list)` |
| Read a local chat | `mcp(codex-chat_codex-chat/codex_read)` |
| Continue a local chat | `mcp(codex-chat_codex-chat/codex_send)` |
| Create a local chat and send its first message | `mcp(codex-chat_codex-chat/codex_create)` |

- **In Antigravity**, select the calling project, open **Settings → Permissions → MCP tools**, choose **Allow** and enter just the text inside the parentheses, such as `codex-chat_codex-chat/codex_cloud_read`. [Antigravity permission rules](https://antigravity.google/docs/permissions/)
- **For manual configuration**, if `~/.gemini/config/projects/<project-id>.json` contains a `permissionGrants.permissionGrants.allow` array, append each required full rule as a string. Preserve existing entries and other settings. This example allows just the three read-only cloud tools without prompting.

```json
[
  "mcp(codex-chat_codex-chat/codex_cloud_environments)",
  "mcp(codex-chat_codex-chat/codex_cloud_list)",
  "mcp(codex-chat_codex-chat/codex_cloud_read)"
]
```

If you see `user denied permission`, check the calling project, the actual MCP server name and the specific tool. Restarting MCP only refreshes tool definitions. Other stdio clients manage their own permissions.

## Use Codex from Antigravity

### Start, read and continue Codex Cloud chats in the background on Windows

The local Antigravity plugin runs the Codex CLI on your computer. Keep it online while using the bridge. [Antigravity Remote Agents](https://antigravity.google/docs/remote-agents/) do not automatically load locally installed plugins.

Sign in to Codex with the ChatGPT account that has access to the chat. No separate API key is required. Check the CLI used by the plugin with the commands below. Run `& $cli login` if signed out. Check that `exec` lists `--cloud`, `--env`, `--model` and `--effort`, and both `resume` commands list `--cloud`.

```powershell
$cli = Join-Path (Get-AppxPackage -Name OpenAI.Codex).InstallLocation 'app\resources\codex.exe'
& $cli login status
& $cli exec --help
& $cli resume --help
& $cli exec resume --help
```

#### Start in a saved environment

Ask “List my Codex Cloud environments. Start a chat in Default environment using GPT-6.2 Astra with high reasoning effort and ask it to wait for my abstract.” Allow `codex_cloud_environments` for lookup and `codex_cloud_create` separately for creation. Pass `{}` for the full list or filter by a name or ID substring.

```json
{"search":"Default"}
```

Read `name` and `id` from the `environments` array. `refreshed_at` records the Desktop cache refresh time. Refresh Cloud environments in Desktop after switching accounts, if an entry is missing or if `refresh_failed` is `true`.

Replace `environment` below with the full returned ID (including any prefix before `~`) or a unique exact name. Creation requires an explicit match. Use the returned chat `id` to check the first reply.

```json
{"environment":"asenvcfg_base","message":"Wait for my abstract","model":"gpt-6.2-astra","effort":"high"}
```

#### Read and continue a chat

In Antigravity, ask “Read the last four messages in my Codex Cloud chat Manuscript review.” Once you have confirmed the recipient, ask “Use GPT-6.2 Sol with extra-high reasoning effort to send ‘Please check the abstract first’ to that cloud chat and check the reply.”

1. Use `codex_cloud_list` to search recent titles by substring. Resolve duplicate titles before proceeding. If you know the full cloud chat UUID, go straight to the read step.

   ```json
   {"search":"Manuscript review","limit":5}
   ```

2. Call `codex_cloud_read` to verify the title and messages. Replace the example UUID in both calls with the same cloud chat `id`. Check that the result has `scope` set to `cloud`.

   ```json
   {"target":"11111111-2222-4333-8444-555555555555","limit":4}
   ```

3. Only when asked to send, call `codex_cloud_send` once. It verifies the cloud chat UUID. Without overrides it submits via [Codex CLI cloud resume](https://github.com/openai/codex/pull/65586). The tool rejects titles, environment configuration IDs, local projects and `delivery` options. It never falls back to a local chat with the same title.

   ```json
   {"target":"11111111-2222-4333-8444-555555555555","message":"Please check the abstract first","model":"gpt-6.2-sol","effort":"xhigh"}
   ```

4. Repeat step 2 to check the reply. `submitted` means the terminal showed the submission. `completed` means the turn finished. `started` means it began. After `unknown`, `failed` or a timeout, check the original chat for the user message, the reply and any pending approvals before considering another send.

Cloud list and read accept a `limit` of 1–30, default 10. The plugin reads the CLI picker and transcript in a private terminal. The picker covers a subset of recent chats. Long messages may be clipped and tool activity may appear. Cloud reads have no `before` pagination.

Both creation and follow-ups accept optional `model` and `effort` values supported by the account and model. When you request a change, the bridge checks the `/model` settings and sends plain text in the same private terminal. This requires an idle chat. Pending approvals, command text or a long draft that cannot be verified can prevent submission.

**Checking the model and effort**. The receipt fields `requested_model` and `requested_effort` describe the request. `model_status` reports the CLI status line. During 1.5.0 testing, the CLI displayed `xhigh` while the Desktop thread summary showed `medium` for the same chat. These fields alone cannot establish which effort the service used for each turn.

If the status line is missing when opening a chat, the plugin reconnects once before entering any input. It never retries creation or sending automatically. If creation returns no chat ID, check recent chats with `codex_cloud_list` before trying again.

### Read local chats across projects

Find the destination project with `codex_projects` and its chats with `codex_list`. For `codex_list`, `codex_read` and `codex_send`, pass either `project_name` or an absolute `project` path. This `codex_read` example reads the latest ten messages in the Research project's Manuscript review chat.

```json
{"project_name":"Research","target":"Manuscript review","limit":10}
```

When `next_before` is a number, pass it as `before` in the next call. For `<thread-id>_<segment-id>.jsonl` logs, the reader joins segments at the boundary saved by Codex and excludes discarded messages. If the indexed `.jsonl` is missing, the reader checks for its exact `.jsonl.zst` counterpart. If an older version reports “Chat rollout filename does not match the selected thread ID”, upgrade to 1.2.1 or later. Use the chat ID returned by `codex_list` for both reading and sending.

### Create a Codex Desktop chat

In Antigravity, ask “Create a standalone Codex chat called Abstract review using gpt-6.2-astra with low reasoning effort. Ask it to wait for my abstract.” The corresponding `codex_create` call takes the following arguments.

```json
{"title":"Abstract review","message":"Wait for my abstract.","model":"gpt-6.2-astra","effort":"low"}
```

To place the chat in a registered Codex project, add `"project_name":"Research"` or its absolute root as `project`. Omit both selectors for a standalone chat with its own working directory. Use the returned `cwd` as `project` and `id` as `target` for `codex_read` or `codex_send`. Model and effort are validated against the account's model catalog. Follow-ups use the chat's existing settings.

### Send a local follow-up and take over in Desktop

**Pass `delivery="desktop"` explicitly for routine follow-ups.** The skill follows this convention. Calling `codex_send` directly without `delivery` selects `auto`, which can start a background writer.

```json
{"project_name":"Research","target":"Manuscript review","message":"Please keep the original terminology.","delivery":"desktop"}
```

| What you want | `delivery` | Behavior |
| --- | --- | --- |
| Leave control with Desktop | `desktop` | Queue only. The bridge never opens a writer for this message. You may need to open an unloaded chat in Desktop. |
| Correct the running task or let the bridge take over | `auto` | Steer an active turn owned by this MCP instance when no earlier messages are waiting. Otherwise queue the message. |
| Run a separate task after this turn | `next` | Queue it for the next turn without steering the current one. Allow a background resume if needed. |

After queuing in `auto` or `next` mode, the bridge gives the original client about 11 seconds to consume the message. If the local daemon is unavailable, the chat is unarchived and this submission is the only pending item, it tries to resume the chat in the background. If another client holds the writer lock, that client retains the queue and may require manual steering.

Desktop may show “open in another app” during a new chat's first turn or a background resume. The worker waits for the running turn and any immediately following turns, then releases the lock when idle. If the old warning remains in Desktop, select **Retry** in the same chat.

`steered` confirms guidance reached the running turn. `started` confirms a background turn began. `queued` means the queue accepted the submission and `dequeued` means the item left the queue. Use `codex_read` with the same chat ID to check the message and reply. Never resubmit a queued message in another mode.

## Use another stdio MCP client

Add this server to your client's MCP configuration (e.g. `mcp_config.json` or `claude_desktop_config.json`). Replace the example path with the absolute path to the server script.

```json
{
  "mcpServers": {
    "codex-chat": {
      "command": "python",
      "args": [
        "-X",
        "utf8",
        "-u",
        "/absolute/path/to/codex-antigravity-bridge/skills/codex-chat/mcp_server.py"
      ]
    }
  }
}
```

If your local Codex data is outside `~/.codex`, set `CODEX_HOME` in the server entry. For cloud tools on Windows when running the server directly from this checkout, use the same interpreter to run `python -m pip install "pyte==0.8.2" "pywinpty>=2.0.10,<4"`.

## From Codex to Antigravity App (Windows)

From the cloned repository, install both directions with `.\install.ps1 -IncludeAntigravityChat`. To install only the Codex skill and the Antigravity delivery sidecar, run the following command.

```powershell
python -X utf8 install_antigravity_chat.py
```

For a custom App installation, pass `--language-server "C:\path\to\Antigravity\resources\bin\language_server.exe"` to the Python installer. It installs the skill under `$CODEX_HOME/skills` (default `~/.codex/skills`) and registers the `codex-chat-delivery` sidecar in `~/.gemini/config`. Both components use Python's standard library.

In Codex, ask **“Use antigravity-chat to read the last three messages in the Antigravity project Research, chat Manuscript review.”** To send, specify the recipient and text. The skill reads saved App transcripts and sends via the App's background sidecar. Keep Antigravity running for delivery. A receipt records submission. Read the same chat to confirm the message and any reply. To turn off delivery, disable the sidecar in Antigravity. [Google's sidecar documentation](https://antigravity.google/docs/sidecars/)

To create an Antigravity chat, ask Codex to “Start an Antigravity chat called Abstract review on Gemini 4 Hydrogen at its lowest thinking level. Ask it to wait for my abstract.” You can run the equivalent commands from the skill's directory.

```powershell
python -X utf8 scripts/chat.py create --title "Abstract review" --message "Wait for my abstract." --model gemini-4-hydrogen --effort low
python -X utf8 scripts/chat.py read "<returned chat ID>" --limit 2
```

Creation uses the project bound to `codex-chat-delivery`. Restart that sidecar in Antigravity if it reports an older worker after upgrading. For existing chats, `send` accepts the same model options across projects. The helper supports `low/medium/high/xhigh` for Gemini 4 Hydrogen and Neon, and `low/medium/high` for Carbon. Pass the full account-available variant ID for other models, including Claude. Antigravity can fall back to Flash when a requested variant is unavailable. Compare the receipt's `requested_model` with the assistant message's `model` field in `read`. If the receipt is uncertain, check the chat title or receipt ID before retrying. [Antigravity models and thinking levels](https://antigravity.google/docs/models/)

## Codex MCP implementation

- The bridge opens the Codex state and queue databases in read-only mode (`?mode=ro`). It checks queue item IDs without reading message bodies from SQLite.
- The reader checks paths under `~/.codex/sessions` or `~/.codex/archived_sessions` and matches the selected thread ID. For segmented chats it validates both logs and follows the recorded history boundary to exclude discarded turns.
- For queued messages, `codex_send` runs `codex queue` with `stdin=DEVNULL` and captured `stdout`/`stderr`, preventing CLI output from corrupting the MCP stdio JSON-RPC stream while preserving receipts and wake warnings in the tool response.
- Local listing, reading and queuing require an explicit `project` path or `project_name`. Local creation accepts an optional project selector.

## Running tests

Tests use temporary data and simulated CLI responses. They send no messages to real chats.

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
