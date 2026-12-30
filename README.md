# Beatzi

Telegram-first beat marketplace starter, with a responsive web storefront and FastAPI backend.

## Included
- Telegram `/start` webhook with Mini App launch button
- Telegram Web App `initData` HMAC verification
- User records keyed by Telegram ID; admin access allowlist
- Public approved-beat catalogue, search, popularity sort, audio previews
- Beat submission with audio + optional cover; admin approval/rejection
- Admin summary, pending moderation, sales listing and user ban endpoints
- Commission policy fixed at 13% in configuration/schema planning

## Important status
This is a tested starter foundation, **not a production payment marketplace yet**.
Real checkout intentionally returns HTTP 501 until a payment provider is integrated.
No money is charged, no seller payout is sent, and purchases are not marked paid by this code.
Before public launch, add Zarinpal request/verify/callback handling, secure file storage (Supabase Storage or S3), seller payout workflow, purchase download entitlements, rate limiting, audit logs, privacy/terms, and production security review.

## Railway setup
1. Push these files to `https://github.com/nwmabeatz-hue/Beatzi`.
2. In Railway, connect that repository to the service.
3. Add a PostgreSQL service in Railway or use Supabase Postgres; set `DATABASE_URL`.
4. Add variables from `.env.example`: `BOT_TOKEN`, `ADMIN_IDS`, `WEBAPP_URL`, `DATABASE_URL`.
5. Set `WEBAPP_URL` to the Railway public domain generated for this service.
6. Deploy. Check `/health`.

## Telegram setup
- Set the BotFather Mini App URL to the deployed `WEBAPP_URL` using `/setmenubutton` or the inline button flow.
- Configure webhook after deploy:
  `https://api.telegram.org/bot<BOT_TOKEN>/setWebhook?url=https://YOUR_DOMAIN/telegram/webhook`
- `ADMIN_IDS` must contain your numeric Telegram user ID, not your username.

## Local run
```bash
python -m venv .venv
pip install -r requirements.txt
uvicorn app:app --reload
```

## Commission
For a paid sale:
- platform fee = floor(amount_toman * 13 / 100)
- seller due = amount_toman - platform fee
The app does not currently create paid sales until a verified payment provider is integrated.
