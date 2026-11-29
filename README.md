# Selaphiel

<p align="center">
  <img src="assets/selaphiel-avatar.png" alt="Selaphiel avatar" width="320">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.2.1-blue" alt="Version 0.2.1">
  <img src="https://img.shields.io/badge/Python-3.10%2B-blue" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/platform-Telegram-26A5E4" alt="Telegram">
  <img src="https://img.shields.io/badge/python--telegram--bot-%3E%3D21-26A5E4" alt="python-telegram-bot >= 21">
  <img src="https://img.shields.io/badge/license-Typezer%E2%88%85%20All%20Rights%20Reserved-darkred" alt="License">
</p>

**Selaphiel** is a manual Telegram forwarding and aggregation bot. Forward a channel post to the
bot in a private chat and Selaphiel reconstructs a clean repost for a configured destination
channel while preserving useful content and attribution.

Selaphiel waits for manually forwarded channel posts, cleans them, and relays them onward.
Administrative commands allow authorized users to manage the active destination.

## What it does

| Stage | Behavior |
|---|---|
| Repost | Reconstructs the message so Telegram's `Forwarded from` header is not carried over |
| Source cleanup | Removes source-channel links, mentions, and Telegram deep links that point back to the source channel |
| Other links | Preserves unrelated links and entities |
| Attribution | Appends a `Source` link to the original public-channel post |
| Media | Reuses Telegram `file_id` values instead of downloading and re-uploading media |
| Albums | Preserves Telegram media groups as a single grouped destination post |
| Access | Can restrict who is allowed to feed posts into the bot |

Supported content types:

- text
- photo
- video
- animation/GIF
- document
- audio
- voice
- photo albums
- video albums
- mixed photo/video albums
- document albums
- audio albums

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
├── tests/                      # regression tests
├── album_buffer.py             # album collection
├── forwardbot.py               # bot runtime
└── requirements.txt
```

## Requirements

- Python 3.10+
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
4. `../config/forwardbotrc.py` (centralized bot configuration)

Create the private config from the example:

```bash
cp config/forwardbotrc.example.py config/forwardbotrc.py
chmod 600 config/forwardbotrc.py
```

Then configure:

| Key | Purpose |
|---|---|
| `ADMIN_USERS` | Administrators authorized to manage the destination; empty allows anyone to administer |
| `CHANNEL_TAG` | Custom destination channel branding |
| `CHANNEL_TAG_EMOJI` | Emoji used in automatic channel branding |
| `STATE_FILE` | Optional destination state file path |
| `BOT_TOKEN` | Telegram bot token from BotFather |
| `TARGET_CHANNEL` | `@username` or numeric `-100...` destination channel ID |
| `ALLOWED_USER_IDS` | User IDs allowed to feed the bot; an empty set allows anyone |
| `SOURCE_LABEL` | Visible text for the appended source attribution link |
| `DISABLE_PREVIEWS` | Disables link previews on text reposts when enabled |
| `ALBUM_DELAY` | Album collection inactivity window in seconds (default: 2.0) |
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

## Administrative commands

| Command | Purpose |
|---|---|
| `/start` | Display help |
| `/help` | Display available commands |
| `/join <channel>` | Bind a destination channel |
| `/leave` | Unbind the destination channel |
| `/status` | Display the active destination |

Commands are available in private chats.

Administrators may also forward posts. Configure an explicit
`ADMIN_USERS` allow-list to prevent unauthorized destination changes.

The active destination is persisted across restarts using
atomic JSON replacement. A failed state write leaves the
existing destination unchanged.

Destination changes are temporarily blocked while an album
is being collected or published.

Public destinations receive a clickable channel tag linking
to the published post. Albums receive only one destination tag.

## Source attribution behavior

For posts forwarded from a **public** channel, Selaphiel appends a direct `Source` link to the
original Telegram post after cleaning source-channel self-links from the reposted body.

For a **private** source channel, Telegram does not provide a public permalink, so Selaphiel cannot
append a public source link.

## Individual user forwarding

Selaphiel supports forwards from individual Telegram users,
including users with hidden forwarding identities.

Channel-originated forwards retain the existing cleaning,
Source attribution and destination branding behavior.

User-originated forwards use Telegram's native copy methods
and receive destination branding without Source attribution.

- Original content, formatting, links and captions are preserved.
- Media groups remain grouped.
- No forwarded-from header is added.
- No Source attribution is added.
- Destination branding links to the newly published post.
- Albums receive a single destination branding link.
- Source-link filtering does not modify user content.
- Existing authorization restrictions remain in effect.

Original content is never truncated to accommodate branding.
Unsupported message edits or insufficient caption space may
prevent branding from being added.

Telegram may reject unsupported message types or skip
attachments during native album copying. Partial copies
are reported without automatic retry.

## Media-group preservation

Forward an entire Telegram album to Selaphiel and the bot will:

- Collect attachments belonging to the same media group.
- Preserve original attachment ordering and captions.
- Remove source-channel self-links while retaining unrelated links.
- Append one Source link per public-channel album.
- Publish attachments together as a Telegram media group.
- Return one repost confirmation per album.
- Suppress duplicate updates within retained process-local history.

The collection window resets whenever a new attachment arrives.
It can be adjusted using `ALBUM_DELAY`.

## Testing

Run the automated regression suite:

    python -m unittest discover -s tests -v

Tests use mocked Telegram API calls and do not require production
credentials or publish content to a live channel.

## Limitations

- Telegram does not provide an explicit album-completion event. Collection uses a configurable inactivity window.
- Late attachments are reported to the sender and are not published separately.
- Duplicate protection retains the most recent 10,000 sealed album identifiers and does not survive restarts.
- Albums contain between 2 and 10 attachments. Incompatible media combinations are rejected.
- Albums without sufficient caption space for source attribution are rejected rather than silently truncated.
- Ambiguous publication failures are not automatically retried. Check the destination before forwarding again.
- Selaphiel is designed around channel-origin forwards, not arbitrary forwarded private messages.
- The destination channel must permit the bot to post.


## Changelog

See [`CHANGELOG.md`](CHANGELOG.md).

## Security

Credential and vulnerability guidance is in [`SECURITY.md`](SECURITY.md).

## Attribution

Third-party attribution is documented in [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md).

## License

Selaphiel is source-visible but **not open source**. Typezer∅ retains all rights.

See [`LICENSE.md`](LICENSE.md).
