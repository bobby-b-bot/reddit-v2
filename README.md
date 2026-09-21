# 🤖 Reddit Trigger Bot

A Python bot that monitors a set of subreddits for trigger words and automatically replies with a random pre-approved message. Configuration is stored in **PostgreSQL** and editable live via a **web UI** — no restarts needed.

---

## ✨ Features

| Feature | Detail |
|---|---|
| 🎯 Trigger detection | Case-insensitive, matches any word/phrase in the trigger list |
| 🎲 Random responses | Picks randomly from your approved reply pool |
| 💾 Postgres persistence | All config and reply history stored in a database |
| 🔄 Hot-reload | Edit subreddits, triggers, and responses live — bot picks up changes within 10 seconds |
| 📡 Stream restart | Changing the subreddit list automatically restarts the comment stream |
| 🌐 Web UI | Browser-based control panel to edit config and view analytics |
| 📊 Analytics | Stats on subreddits, trigger words, activity by hour/day, top authors |
| 🐳 Docker | One-command deploy with `docker compose up` |
| 🔁 Auto-restart | Bot recovers automatically from network/API errors |

---

## 📁 Project Structure

```
reddit-trigger-bot/               ← repo root
├── src/
│   └── redditbot/                ← installable Python package
│       ├── __init__.py
│       ├── __main__.py           # python -m redditbot  /  reddit-bot CLI
│       ├── bot.py                # Reddit comment stream + reply logic
│       ├── config.py             # Settings + BotDataWatcher (hot-reload)
│       ├── db.py                 # All Postgres operations + analytics queries
│       ├── web_ui.py             # Flask web UI + REST API
│       └── templates/
│           └── index.html        # Browser UI (Config + Analytics tabs)
├── tests/
│   ├── __init__.py
│   ├── test_bot.py               # Unit tests for trigger detection logic
│   └── test_db.py                # Unit tests for DB helpers
├── main.py                       # Convenience root entry point
├── pyproject.toml                # Package metadata + tool config
├── requirements.txt              # Plain pip install compat
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

---

## 🚀 Quick Start (Docker — recommended)

### 1. Clone the repo
```bash
git clone https://github.com/your-username/reddit-trigger-bot.git
cd reddit-trigger-bot
```

### 2. Set up credentials
```bash
cp .env.example .env
```

Edit `.env` with your Reddit API credentials (see [Getting Reddit credentials](#getting-reddit-api-credentials)):
```env
REDDIT_CLIENT_ID=your_client_id
REDDIT_CLIENT_SECRET=your_client_secret
REDDIT_USERNAME=your_bot_username
REDDIT_PASSWORD=your_bot_password
REDDIT_USER_AGENT=python:reddit-trigger-bot:v1.0 (by /u/your_bot_username)
DATABASE_URL=postgresql://bot_user:bot_password@db:5432/reddit_bot
```

### 3. Start everything
```bash
docker compose up -d
```

Postgres starts first, tables are created automatically, defaults are seeded, then the bot connects.

### 4. Open the Web UI
```
http://localhost:5000
```

Edit subreddits, trigger words, and responses from your browser. The bot picks up changes within 10 seconds — no restart needed.

---

## 🛠 Local Development (without Docker)

### 1. Create a virtual environment
```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -e ".[dev]"       # installs package + dev deps (pytest etc.)
```

### 2. Set up Postgres
Make sure you have a local Postgres instance running, then create a database:
```sql
CREATE DATABASE reddit_bot;
```

### 3. Configure `.env`
```bash
cp .env.example .env
# Edit .env — set DATABASE_URL to your local Postgres connection string
```

### 4. Run
```bash
# Any of these work:
python main.py          # convenience wrapper
python -m redditbot     # run as a module
reddit-bot              # if installed via pip
```

Tables are created automatically on first run.

### 5. Run tests
```bash
pytest
```

---

## ⚙️ Configuration

All bot configuration lives in the **`bot_config` Postgres table** and is editable via the Web UI at `http://localhost:5000`.

| Setting | Description |
|---|---|
| `subreddits` | List of subreddits to monitor (without `r/`) |
| `trigger_words` | Phrases that trigger a reply (case-insensitive) |
| `responses` | Pool of approved replies — one is chosen at random |

### Environment Variables

Set these in your `.env` file:

| Variable | Required | Default | Description |
|---|---|---|---|
| `REDDIT_CLIENT_ID` | ✅ | — | Reddit app client ID |
| `REDDIT_CLIENT_SECRET` | ✅ | — | Reddit app client secret |
| `REDDIT_USERNAME` | ✅ | — | Bot's Reddit username |
| `REDDIT_PASSWORD` | ✅ | — | Bot's Reddit password |
| `REDDIT_USER_AGENT` | ✅ | — | Reddit API user agent string |
| `DATABASE_URL` | ✅ | — | Postgres connection string |
| `DB_POLL_INTERVAL` | ❌ | `10` | Seconds between DB config polls |
| `WEB_UI_USERNAME` | ❌ | `admin` | Web UI login username |
| `WEB_UI_PASSWORD` | ❌ | _(empty)_ | Web UI password — leave blank to disable auth |

---

## 🗄️ Database Schema

Tables are created automatically on startup.

### `bot_config`
Stores bot configuration as JSONB arrays.

| Column | Type | Description |
|---|---|---|
| `key` | TEXT PK | `subreddits`, `trigger_words`, or `responses` |
| `value` | JSONB | Array of strings |
| `updated_at` | TIMESTAMPTZ | Updated on every save (drives hot-reload) |

### `replied_comments`
Tracks every comment the bot has replied to, with metadata for analytics.

| Column | Type | Description |
|---|---|---|
| `comment_id` | TEXT PK | Reddit comment ID |
| `subreddit` | TEXT | Which subreddit the comment was in |
| `trigger` | TEXT | Which trigger word matched |
| `author` | TEXT | Reddit username of the commenter |
| `response` | TEXT | The reply the bot sent |
| `replied_at` | TIMESTAMPTZ | When the bot replied |

---

## 🌐 Web UI

Access at **`http://localhost:5000`**

### ⚙️ Config Tab
- **Subreddits** — tag-style input (type + Enter to add, `×` to remove)
- **Trigger Words** — same tag-style input, supports multi-word phrases
- **Responses** — each response is a resizable textarea; add/remove freely
- **Save** — writes to Postgres; bot hot-reloads within `DB_POLL_INTERVAL` seconds

### 📊 Analytics Tab
- **KPI cards** — total replies, unique subreddits, unique authors, first/last reply
- **Replies over time** — sparkline chart with 7d / 30d / 90d toggle
- **Top subreddits** — horizontal bar chart
- **Top trigger words** — which phrases fire most
- **Activity by hour** — 24-hour UTC breakdown
- **Activity by day of week** — Mon–Sun breakdown
- **Top authors** — users who triggered the bot most

---

## 🐳 Docker Reference

```bash
# Start all services in the background
docker compose up -d

# View live bot logs
docker compose logs -f bot

# Rebuild the image after code changes
docker compose up -d --build bot

# Stop all services
docker compose down

# Stop and wipe the database (fresh start)
docker compose down -v
```

---

## 📊 Analytics API

The web UI exposes a simple REST endpoint you can query directly:

```
GET /api/stats?days=30
```

Returns a JSON object with:

```json
{
  "overview":     { "total_replies": 42, "unique_subreddits": 3, ... },
  "by_subreddit": [ { "subreddit": "learnpython", "replies": 20 }, ... ],
  "by_trigger":   [ { "trigger": "help me", "hits": 15 }, ... ],
  "by_hour":      [ { "hour": 0, "replies": 2 }, ... ],
  "by_dow":       [ { "day": "Mon", "replies": 8 }, ... ],
  "over_time":    [ { "day": "2026-09-01", "replies": 5 }, ... ],
  "top_authors":  [ { "author": "some_user", "triggers": 4 }, ... ]
}
```

---

## 🔑 Getting Reddit API Credentials

1. Go to **https://www.reddit.com/prefs/apps**
2. Scroll down and click **"Create another app…"**
3. Fill in:
   - **Name**: anything (e.g. `my-trigger-bot`)
   - **Type**: select **script**
   - **Redirect URI**: `http://localhost:8080`
4. Click **Create app**
5. Copy the **client ID** (shown under the app name) and **client secret**
6. Use your bot account's **username** and **password** in `.env`

> ⚠️ Make sure your Reddit account has **at least some karma** and is not brand new — Reddit rate-limits new accounts.

---

## 📝 Logging

The bot logs to both **stdout** (visible in `docker compose logs`) and **`bot.log`** (persisted via Docker volume).

Log levels:
- `INFO` — normal operation (trigger found, reply sent, config reloaded)
- `WARNING` — recoverable issues (API rate limit, DB poll failure)
- `ERROR` — network/server errors (bot will retry automatically)

---

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit your changes: `git commit -m "Add my feature"`
4. Push and open a Pull Request

---

## 📄 License

This project is licensed under the [MIT License](LICENSE) — do whatever you want with it.
