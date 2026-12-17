# 👑 Bobby B Bot — Reddit version

[![CI](https://github.com/bobby-b-bot/reddit-v2/actions/workflows/ci.yml/badge.svg)](https://github.com/bobby-b-bot/reddit-v2/actions/workflows/ci.yml) [![Latest release](https://img.shields.io/github/v/release/bobby-b-bot/reddit-v2)](https://github.com/bobby-b-bot/reddit-v2/releases/latest) [![Docker image](https://img.shields.io/badge/docker-ghcr.io-2496ED?logo=docker&logoColor=white)](https://github.com/orgs/bobby-b-bot/packages/container/package/reddit-v2) [![License](https://img.shields.io/github/license/bobby-b-bot/reddit-v2)](LICENSE) [![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/) [![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff) ![Subreddit subscribers](https://img.shields.io/reddit/subreddit-subscribers/bobby_b_bot.svg?style=social) [![Ko-fi](https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/L3L814HD5)

The Reddit version of Bobby B Bot: write one of its keywords in a comment in a subreddit the bot listens on, or tag the bot's account anywhere on Reddit, and it replies with a random quote.

This is version 2, a rewrite built on the [simple-reddit-trigger-bot](https://github.com/fzanettini/simple-reddit-trigger-bot) template. The original bot is kept at the [`legacy-v1` tag of bobby-b-bot/reddit](https://github.com/bobby-b-bot/reddit/tree/legacy-v1).

---

## 💬 How to use it

- **Keywords:** write `bobby b`, `bobbyb` or `bobby-b` in a comment, in any case. They also match inside longer words, so "BobbyB's" works too.
- **Tagging:** mention the bot's username (`u/…`) in a comment, in any subreddit, and it replies even without a keyword.
- **Subreddits:** out of the box the bot listens on r/freefolk, r/oldfreefolk, r/conspiracyfolk, r/TheTrueFreefolk, r/GarlicBreadMemes, r/Hostworld, r/MemeWorldWar, r/PrequelMemes, r/lotrmemes, r/trebuchetmemes, r/Gendrya, r/GendryWinsTheThrone, r/shittyadviceanimals, r/classicwow, r/bsft, r/AKnightoftheSeven and r/AKOTSKTV.

The bot only listens on those subreddits to avoid spamming others, and follows Reddit's bot rules and best practices ([bottiquette](https://www.reddit.com/r/Bottiquette/wiki/bottiquette)). It never replies to AutoModerator, to itself, or to blocked bots like u/GoodBot_BadBot and u/B0tRank.

---

## ✨ What's new in version 2

| | Version 1 | Version 2 |
|---|---|---|
| Configuration | `subs.json`, `blocked_users.json`, plus `quotes.json` and `triggers.json` in the [utils](https://github.com/bobby-b-bot/utils) repo | Edited live in a password-protected web control panel, stored in Postgres |
| Replies to | Keywords in listed subreddits | Keywords in listed subreddits, and tags from anywhere |
| History | `posts_replied_to.txt` | Database, with analytics: replies over time, keyword vs. tag, top subreddits, keywords and users |
| Running it | `praw.ini`, `.env`, cloning two repos side by side | One `docker compose up -d`, or a stack in Dockhand / Portainer |
| Safety | — | Optional hourly cap, per-user cooldown and per-thread limit; automatic recovery from Reddit errors |

The [utils](https://github.com/bobby-b-bot/utils) repo is no longer used. This version, like the [Telegram](https://github.com/bobby-b-bot/telegram-v2) and [Discord](https://github.com/bobby-b-bot/discord-v2) versions 2, starts with a copy of its quotes and keeps its own list in the control panel.

---

## 🚀 Running it

1. Create a Reddit app of type **script** at https://www.reddit.com/prefs/apps for the bot's account.
2. Clone this repo and create a `.env` file next to `docker-compose.yml` (or enter the same variables in Dockhand / Portainer):

   ```env
   REDDIT_CLIENT_ID=your_client_id
   REDDIT_CLIENT_SECRET=your_client_secret
   REDDIT_USERNAME=the_bot_username
   REDDIT_PASSWORD=the_bot_password
   REDDIT_USER_AGENT=python:bobby-b-bot:v2.0 (by /u/your_username)
   POSTGRES_PASSWORD=pick_a_strong_password
   WEB_UI_PASSWORD=pick_another_strong_password
   ```

3. Start it:

   ```bash
   docker compose up -d
   ```

4. Open the control panel at http://localhost:5000 and log in as `admin` with `WEB_UI_PASSWORD`. Port 5000 taken? Set `WEB_UI_PORT` (e.g. `WEB_UI_PORT=5001`) in `.env` or Dockhand / Portainer instead of editing `docker-compose.yml`. To keep the panel off your network, reachable only through an SSH tunnel or a reverse proxy, set `WEB_UI_BIND=127.0.0.1` the same way.

> ⚠️ **A new install starts replying right away** in all the subreddits listed above, with the three keywords and 68 quotes. To try it somewhere safe first, point `BOT_DEFAULTS_FILE` at a file of your own (see the template docs below) before the first start.

These defaults come from [`src/redditbot/defaults.json`](src/redditbot/defaults.json) and are only used for an **empty** database. After the first start, the control panel is where subreddits, keywords, quotes and blocked users are changed; editing the file then has no effect.

All other settings (rate limits, matching mode, logging, timezone, branding, the analytics API, running the tests) work exactly as in the template: see the [template's README](https://github.com/fzanettini/simple-reddit-trigger-bot#readme).

### Updating

Each release is listed under [Releases](https://github.com/bobby-b-bot/reddit-v2/releases), with what changed and anything to do when updating, and publishes a ready-built image: `ghcr.io/bobby-b-bot/reddit-v2:<version>`. `docker-compose.yml` runs that image. To stay on one release, set `BOT_VERSION` (e.g. `BOT_VERSION=2.0.0`) in `.env` or Dockhand / Portainer; unset means the latest.

```bash
git pull                 # the new docker-compose.yml, if it changed
docker compose pull      # download the release's image
docker compose up -d     # restart the bot on it
```

Run all three: `docker-compose.yml` and the image go together. An image already on your server, `latest` included, doesn't update by itself: `docker compose pull` gets the new one.

To go back, set `BOT_VERSION` to the previous release and run the last two commands. Going back to **2.0.0** also needs its `docker-compose.yml`, because 2.0.1 changed how the database password is passed (an older image with the newer file fails with `fe_sendauth: no password supplied`): `git checkout v2.0.0 -- docker-compose.yml`, and `git checkout HEAD -- docker-compose.yml` to return to the current one. Changed the code yourself? `docker compose up -d --build` builds it from this folder instead.

### Changing the database password

Postgres reads `POSTGRES_PASSWORD` only when it first creates the database, so changing the variable alone locks the bot out. Change it inside Postgres first:

```bash
docker compose exec db psql -U bot_user -d reddit_bot -c '\password bot_user'   # asks for the new one twice
```

Then set `POSTGRES_PASSWORD` to the same value (in `.env` or Dockhand / Portainer) and run `docker compose up -d`. A long random password made of letters and digits, e.g. from `openssl rand -hex 24`, is easiest to copy around.

---

## 🔄 Updating from the template

This repo shares the template's history, so its fixes and features can be pulled in:

```bash
git remote add template https://github.com/fzanettini/simple-reddit-trigger-bot.git   # once
git pull template main
```

Only `README.md`, `LICENSE` and `src/redditbot/defaults.json` differ from the template. If one of them conflicts, keep this repo's version (`git checkout --ours <file>`).

---

## 🤝 How to contribute

Feature requests such as new quotes or more subreddits to run the bot on are welcome via issues on GitHub! You can also contribute by donating via [Ko-fi](https://ko-fi.com/L3L814HD5) or [PayPal](http://paypal.me/FSZanettini) to keep the servers running.

## 📄 License

[MIT](LICENSE)
