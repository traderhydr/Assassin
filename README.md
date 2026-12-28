# TradingView to Telegram signal bot

TradingView alert -> `POST /webhook` -> checks -> Telegram channel.

## Setup
1. In Telegram, message @BotFather, send `/newbot`, and copy the token.
2. Add the bot to your channel as an admin with permission to post.
3. Deploy to a host that gives you a public HTTPS URL. Run `python3 bot.py` with
   the variables in `.env.example` set in the host's settings (the bot does not
   read `.env` files itself). Never commit the token: this repo is public.
4. In TradingView, turn on two-factor authentication (required for webhooks).
5. Add `signal_example.pine` to a chart and enter the same secret in its settings.
6. Create an alert: condition = the indicator, "Any alert() function call";
   Notifications -> Webhook URL = `https://YOUR-HOST/webhook`.

Anyone you share the chart or script settings with can see the secret.

## Limits
- Duplicate detection and the send queue are in memory; a restart clears them.
- `signals.jsonl` records signals, not whether they won or lost.

## Test
    python3 -m unittest -v
