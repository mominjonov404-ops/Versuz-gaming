# VERSUZ GAME — Telegram bot

Bot username: `@versuzgame_bot`  
Stack: Python 3 + Aiogram 3 + Supabase PostgreSQL + Render Web Service.

## What is implemented in this build

- `/start` menu, game catalog, profile, TOP-10 and daily bonus.
- Group lobby: create room, join, start and cancel; private `/start` is required before a player can join.
- Private role delivery for Impostor and Mafia.
- Impostor/Mafia vote collection and round result calculation.
- Group RPS choices and result calculation.
- Secret-number, quick-answer, emoji-guess and word-chain group rounds.
- Two-truths submission and vote flow.
- Drawing-guess round with private word for the host.
- Taboo host word and forbidden-word checks.
- Who-am-I: each player's character is sent privately to the other players, not to that player; the player submits their guess to the bot.
- Solo practice against the bot for RPS, secret number, quick answer, emoji guess and word chain.
- Support/suggestion intake, admin statistics, game on/off controls, donation text setting and broadcast queue.
- Group activity tracking and rate-limited proactive prompts.
- Webhook mode for Render Web Service; polling mode remains available for local testing.

## Supabase status

The connected Supabase project already contains the required `vg_*` tables and columns. Their constraints and indexes were inspected. RLS is enabled on all `vg_*` tables; no `anon` or `authenticated` table grants were found, while `service_role` has the required privileges. No schema migration was needed for this code update, so the existing database was not altered.

The bot uses `SUPABASE_SERVICE_ROLE_KEY` only on the server. Never put it in a public frontend or commit it to GitHub.

## Render deployment

This repository is configured as a **Free Web Service**, not a Background Worker. Render's free tier does not support free Background Workers. Render supplies `RENDER_EXTERNAL_URL`; the app uses it to register the Telegram webhook.

Set these environment variables in the Render service:

- `BOT_TOKEN` — token from BotFather.
- `BOT_USERNAME` — `versuzgame_bot`.
- `SUPABASE_URL` — your Supabase project URL.
- `SUPABASE_SERVICE_ROLE_KEY` — Supabase service-role key (secret).
- `ADMIN_IDS` — your numeric Telegram user ID(s), comma-separated.
- `WEBHOOK_SECRET` — optional. If omitted, the app derives a valid webhook secret from the bot token. Never publish it.

Health endpoint: `/health`.

**Free-tier limitation:** Render free web services can spin down after inactivity and take time to wake up. The webhook wakes the service when Telegram sends an update, but this is not equivalent to a guaranteed 24/7 production worker. Background prompts and queued broadcasts run only while the web service process is awake. Continuous always-on operation requires an always-on hosting plan.

## Telegram setup

1. Add `@versuzgame_bot` to a group and allow it to send messages.
2. For ordinary group-message activity tracking, disable Group Privacy in BotFather; otherwise Telegram limits which group messages the bot receives.
3. Every player must open the bot and press `/start` before joining a game that sends private information.
4. The admin opens the bot and sends `/admin` after `ADMIN_IDS` is configured.

## Important implementation boundary

This is an improved MVP build, not yet a fully load-tested production release. Real Telegram end-to-end tests are still required for simultaneous games, webhook delivery, private-message permissions, vote concurrency, and broadcast rate limits. Do not describe it as fully tested until those checks pass.

## Security

- Do not commit `.env` or secrets.
- Never expose the service-role key in browser code.
- Keep `ADMIN_IDS` restricted to trusted administrators.

## Checks performed on this build

- `python -m py_compile main.py` — passed.
- `python -m unittest discover -s tests -v` — 5 static checks passed.
- PostgREST URL construction was checked to retain `/rest/v1/`.
- Live Telegram webhook, Bot API delivery, and full multi-user game sessions have **not** been end-to-end tested in this environment. Treat this archive as an improved test build until those checks pass.
