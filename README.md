# Selaphiel

<p align="center">
  <img src="assets/selaphiel-avatar.png" alt="Selaphiel avatar" width="320">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.1.0-blue" alt="Version 0.1.0">
  <img src="https://img.shields.io/badge/Python-3.9%2B-blue" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/platform-Telegram-26A5E4" alt="Telegram">
  <img src="https://img.shields.io/badge/python--telegram--bot-%3E%3D21-26A5E4" alt="python-telegram-bot >= 21">
  <img src="https://img.shields.io/badge/license-Typezer%E2%88%85%20All%20Rights%20Reserved-darkred" alt="License">
</p>

**Selaphiel** is a manual Telegram forwarding and aggregation bot. Forward a channel post to the
bot in a private chat and Selaphiel reconstructs a clean repost for a configured destination
channel while preserving useful content and attribution.

It is intentionally commandless and deliberate: Selaphiel waits for a forwarded channel post,
cleans it, then relays it onward.

## What it does

| Stage | Behavior |
|---|---|
| Repost | Reconstructs the message so Telegram's `Forwarded from` header is not carried over |
| Source cleanup | Removes source-channel links, mentions, and Telegram deep links that point back to the source channel |
| Other links | Preserves unrelated links and entities |
| Attribution | Appends a `Source` link to the original public-channel post |
| Media | Reuses Telegram `file_id` values instead of downloading and re-uploading media |
| Access | Can restrict who is allowed to feed posts into the bot |

Supported content types:

- text
- photo
- video
- animation/GIF
- document
- audio
- voice

## Privacy and operating model

Selaphiel handles only forwarded channel posts received in a **private chat with the bot**. It does
not passively monitor arbitrary conversations or scrape Telegram history.

The bot can be restricted through `ALLOWED_USER_IDS`; using an explicit allow-list is recommended
for private deployments.

## Repository layout

```text
Selaphiel/
├── assets/                     # project/avatar artwork
├── config/                     # checked-in example config only
├── docs/                       # attribution and public documentation
├── CHANGELOG.md
├── LICENSE.md
├── README.md
├── SECURITY.md
├── forwardbot.py               # bot runtime
└── requirements.txt
```

## Requirements

- Python 3.9+
- `python-telegram-bot >= 21`
- Telegram bot token from BotFather
- destination channel where the bot has permission to post

Install Python dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Selaphiel resolves its private runtime configuration in this order:

1. `SELAPHIEL_CONFIG`
2. `./config/forwardbotrc.py`
3. `./forwardbotrc.py` (legacy fallback)

Create the private config from the example:

```bash
cp config/forwardbotrc.example.py config/forwardbotrc.py
chmod 600 config/forwardbotrc.py
```

Then configure:

| Key | Purpose |
|---|---|
| `BOT_TOKEN` | Telegram bot token from BotFather |
| `TARGET_CHANNEL` | `@username` or numeric `-100...` destination channel ID |
| `ALLOWED_USER_IDS` | User IDs allowed to feed the bot; an empty set allows anyone |
| `SOURCE_LABEL` | Visible text for the appended source attribution link |
| `DISABLE_PREVIEWS` | Disables link previews on text reposts when enabled |
| `EXTRA_BLOCKED` | Additional handles whose links/mentions should always be removed |

You may explicitly point to another config location:

```bash
export SELAPHIEL_CONFIG="/path/to/forwardbotrc.py"
```

## Telegram setup

1. Create a bot through BotFather.
2. Add the token to your private `forwardbotrc.py`.
3. Configure the destination channel.
4. Add Selaphiel as an administrator of the destination channel with permission to post.
5. Set `ALLOWED_USER_IDS` to the users who may feed posts into the bot.
6. Start Selaphiel.

```bash
python forwardbot.py
```

Then DM the bot a post forwarded from a Telegram channel.

## Source attribution behavior

For posts forwarded from a **public** channel, Selaphiel appends a direct `Source` link to the
original Telegram post after cleaning source-channel self-links from the reposted body.

For a **private** source channel, Telegram does not provide a public permalink, so Selaphiel cannot
append a public source link.

## Limitations

- Multi-photo/media-group albums currently repost as individual messages rather than one album.
- Selaphiel is designed around channel-origin forwards, not arbitrary forwarded private messages.
- The destination channel must permit the bot to post.

Media-group batching is planned for a future release.

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md).

## Security

Credential and vulnerability guidance is in [`SECURITY.md`](SECURITY.md).

## Attribution

Third-party attribution is documented in [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md).

## License

Selaphiel is source-visible but **not open source**. Typezer∅ retains all rights.

See [`LICENSE.md`](LICENSE.md).
