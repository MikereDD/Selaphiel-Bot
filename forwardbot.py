#!/usr/bin/env python3
# file:    forwardbot.py
# author:  Typezer∅
# version: 0.2.1
# desc:    Repost forwarded Telegram messages to a destination channel.
#          Channel forwards are cleaned, attributed and branded.
#          Individual user forwards retain branding without Source attribution.
#          Media groups are preserved in both forwarding modes.
#
# requires: python-telegram-bot >= 21   ->  pip install "python-telegram-bot>=21"
# config:   copy config/forwardbotrc.example.py to config/forwardbotrc.py
# run:      python3 forwardbot.py

import re
import json
import tempfile
from html import escape
from html import escape as html_escape
from html.parser import HTMLParser
import logging
import os
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from telegram import (
    Update,
    MessageOriginChannel,
    MessageOriginUser,
    MessageOriginHiddenUser,
    MessageEntity,
    LinkPreviewOptions,
    InputMediaPhoto,
    InputMediaVideo,
    InputMediaDocument,
    InputMediaAudio,
)
from album_buffer import AlbumBuffer
from telegram.constants import ParseMode
from telegram.ext import Application, MessageHandler, CommandHandler, ContextTypes, filters

def _candidate_config_paths():
    env_path = os.environ.get("SELAPHIEL_CONFIG")
    candidates = []

    if env_path:
        candidates.append(Path(env_path).expanduser())

    repo_dir = Path(__file__).resolve().parent
    candidates.extend([
        repo_dir / "config" / "forwardbotrc.py",
        repo_dir / "forwardbotrc.py",
        repo_dir.parent / "config" / "forwardbotrc.py",  # legacy fallback
    ])

    seen = []
    for path in candidates:
        path = path.resolve()
        if path not in seen:
            seen.append(path)
    return seen


def _load_config():
    for path in _candidate_config_paths():
        if not path.is_file():
            continue

        spec = spec_from_file_location("selaphiel_config", path)
        if spec is None or spec.loader is None:
            continue

        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, path

    searched = "\n - ".join(str(path) for path in _candidate_config_paths())
    raise SystemExit(
        "Missing Selaphiel configuration. Copy "
        "config/forwardbotrc.example.py to config/forwardbotrc.py or set "
        f"SELAPHIEL_CONFIG. Searched:\n - {searched}"
    )

cfg, CONFIG_PATH = _load_config()
BOT_TOKEN = cfg.BOT_TOKEN
TARGET_CHANNEL = cfg.TARGET_CHANNEL
BOT_NAME = "Selaphiel"
BOT_VERSION = "0.2.1"

ADMIN_USERS = set(getattr(cfg, "ADMIN_USERS", None) or [])
ALLOWED_USER_IDS = set(getattr(cfg, "ALLOWED_USER_IDS", None) or [])
FORWARDERS = ADMIN_USERS | ALLOWED_USER_IDS

CHANNEL_TAG = getattr(cfg, "CHANNEL_TAG", "")
CHANNEL_TAG_EMOJI = getattr(cfg, "CHANNEL_TAG_EMOJI", "🤖")
SOURCE_LABEL = getattr(cfg, "SOURCE_LABEL", "Source")
ALBUM_DELAY = float(getattr(cfg, "ALBUM_DELAY", 2.0))
DISABLE_PREVIEWS = bool(getattr(cfg, "DISABLE_PREVIEWS", True))
EXTRA_BLOCKED = set(getattr(cfg, "EXTRA_BLOCKED", set()))

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s | %(message)s", level=logging.INFO
)
log = logging.getLogger("forwardbot")

# Prevent Telegram API credentials appearing in HTTP logs.
logging.getLogger("httpx").setLevel(logging.CRITICAL + 1)
logging.getLogger("httpcore").setLevel(logging.CRITICAL + 1)


APP_DIR = Path(__file__).resolve().parent

STATE_FILE = Path(
    getattr(
        cfg,
        "STATE_FILE",
        APP_DIR / "forwardbot.state.json",
    )
).expanduser()


def load_state() -> dict:
    """Saved channel info. If never written, fall back to configured TARGET_CHANNEL;
    an explicit /leave persists target=null."""
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {"target": TARGET_CHANNEL}


def save_state(target, username=None, title=None):
    payload = {
        "target": target,
        "username": username,
        "title": title,
    }

    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=STATE_FILE.parent,
            prefix=f".{STATE_FILE.name}.",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)

            json.dump(payload, stream)
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, STATE_FILE)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


_state = load_state()
ACTIVE_TARGET = _state.get("target")        # id or @username used for sending
ACTIVE_USERNAME = _state.get("username")    # public username, for the tag link
ACTIVE_TITLE = _state.get("title")          # channel title, for tag/display


def is_admin(user) -> bool:
    """May run admin commands (/join, /leave, /status). Empty ADMIN_USERS = open."""
    return not ADMIN_USERS or (user is not None and user.id in ADMIN_USERS)


def can_forward(user) -> bool:
    """May feed posts to the bot: admins plus any extra allowed users."""
    return not FORWARDERS or (user is not None and user.id in FORWARDERS)


HELP_TEXT = (
    f"{BOT_NAME} - forward a channel or user message to me. "
    "Channel forwards are cleaned and attributed. "
    "User forwards retain their content and destination branding, without Source attribution. "
    "Neither retains the forwarded-from header.\\n\\n"
    "Commands:\n"
    "/join <@channel> - set the channel I post to (I must be an admin there)\n"
    "/leave - stop posting / unbind the channel\n"
    "/status - show the current target\n"
    "/help - show this message"
)


def stylize(name: str, emoji: str) -> str:
    """Render a name in squared block letters (A-Z -> U+1F130..) with an emoji
    dropped in the middle, e.g. 'DoomPosting' -> DOOMP[emoji]STING."""
    boxed = [chr(0x1F130 + ord(c) - 65) if "A" <= c <= "Z" else c
             for c in name.upper()]
    mid = len(boxed) // 2
    boxed.insert(mid, f" {emoji} " if emoji else "")
    return "".join(boxed)


def strip_self_links(html: str, blocked: set) -> str:
    """Remove anchors / @mentions / bare t.me URLs that point at the source
    channel (or any EXTRA_BLOCKED handle). All other links are left untouched."""
    if not html:
        return html

    handles = {u.lstrip("@").lower() for u in blocked if u}

    def is_self_href(href: str) -> bool:
        h = href.lower().strip()
        for u in handles:
            if re.search(rf'(?:t|telegram)\.me/{re.escape(u)}(?:/|\b)', h):
                return True
            if re.search(rf'tg://resolve\?domain={re.escape(u)}\b', h):
                return True
        return False

    # drop whole <a ...>...</a> blocks whose href is a self link
    def anchor_sub(m: re.Match) -> str:
        return "" if is_self_href(m.group(1)) else m.group(0)

    html = re.sub(r'<a\s+href="([^"]*)"[^>]*>.*?</a>', anchor_sub, html,
                  flags=re.IGNORECASE | re.DOTALL)

    # drop bare @mentions and bare t.me/<user> URLs of blocked handles
    for u in handles:
        html = re.sub(rf'(?<![\w@])@{re.escape(u)}\b', "", html, flags=re.IGNORECASE)
        html = re.sub(rf'https?://(?:t|telegram)\.me/{re.escape(u)}\b[^\s<]*', "",
                      html, flags=re.IGNORECASE)

    # tidy leftover whitespace / blank lines
    html = re.sub(r'[ \t]{2,}', ' ', html)
    html = re.sub(r'\n{3,}', '\n\n', html)
    return html.strip()


class CaptionTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def caption_length(caption):
    parser = CaptionTextParser()
    parser.feed(caption or "")
    parser.close()

    return len(
        "".join(parser.parts).encode("utf-16-le")
    ) // 2


def album_caption(msg, include_source=False):
    origin = msg.forward_origin
    src_user = (origin.chat.username or "").lower()

    blocked = set(EXTRA_BLOCKED)
    if src_user:
        blocked.add(src_user)

    body = strip_self_links(msg.caption_html or "", blocked)

    attribution = ""
    if include_source and src_user:
        attribution = (
            f'🔗 <a href="https://t.me/{src_user}/'
            f'{origin.message_id}">{escape(str(SOURCE_LABEL))}</a>'
        )

    return "\n\n".join(
        part for part in (body, attribution) if part
    ) or None


def make_album_media(msg, caption):
    kwargs = {
        "caption": caption,
        "parse_mode": ParseMode.HTML,
    }

    if msg.photo:
        return InputMediaPhoto(msg.photo[-1].file_id, **kwargs)
    if msg.video:
        return InputMediaVideo(msg.video.file_id, **kwargs)
    if msg.document:
        return InputMediaDocument(msg.document.file_id, **kwargs)
    if msg.audio:
        return InputMediaAudio(msg.audio.file_id, **kwargs)

    raise ValueError("Unsupported album attachment type")


def utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


async def add_user_destination_tag(
    msg, bot, target, username, title,
    message_id, permalink_id,
):
    if not username:
        return True

    label = CHANNEL_TAG or stylize(
        title or username,
        CHANNEL_TAG_EMOJI,
    )

    if not label:
        return False

    text = getattr(msg, "text", None)

    if text is not None:
        body = text
        entities = tuple(
            getattr(msg, "entities", None) or ()
        )
        limit = 4096
        is_text = True

    elif any(
        getattr(msg, field, None)
        for field in (
            "photo", "video", "animation",
            "document", "audio", "voice",
            "paid_media",
        )
    ):
        body = getattr(msg, "caption", None) or ""
        entities = tuple(
            getattr(msg, "caption_entities", None) or ()
        )
        limit = 1024
        is_text = False

    else:
        return False

    prefix = body + ("\n\n" if body else "")
    tagged = prefix + label

    if utf16_length(tagged) > limit:
        return False

    link = MessageEntity(
        type=MessageEntity.TEXT_LINK,
        offset=utf16_length(prefix),
        length=utf16_length(label),
        url=f"https://t.me/{username}/{permalink_id}",
    )

    entities = (*entities, link)

    if is_text:
        await bot.edit_message_text(
            chat_id=target,
            message_id=message_id,
            text=tagged,
            entities=entities,
            link_preview_options=getattr(
                msg, "link_preview_options", None
            ),
        )
    else:
        await bot.edit_message_caption(
            chat_id=target,
            message_id=message_id,
            caption=tagged,
            caption_entities=entities,
            show_caption_above_media=getattr(
                msg, "show_caption_above_media", None
            ),
        )

    return True


async def publish_user_message(msg, bot):
    target = ACTIVE_TARGET
    destination_username = ACTIVE_USERNAME
    title = ACTIVE_TITLE

    if not target:
        await msg.reply_text(
            "No channel bound. Use /join <@channel> first."
        )
        return

    try:
        sent = await bot.copy_message(
            chat_id=target,
            from_chat_id=msg.chat_id,
            message_id=msg.message_id,
        )
    except Exception:
        log.exception("User message copy failed")
        await msg.reply_text(
            "Repost failed. Check the destination before retrying."
        )
        return

    tag_added = False

    try:
        tag_added = await add_user_destination_tag(
            msg, bot, target, destination_username,
            title, sent.message_id, sent.message_id,
        )
    except Exception:
        log.exception(
            "User destination tag failed; post was published"
        )

    confirmation = "✓ Reposted."

    if not tag_added:
        confirmation += " Destination tag could not be added."

    await msg.reply_text(confirmation)


async def publish_user_album(messages, bot):
    first = messages[0]
    target = ACTIVE_TARGET
    destination_username = ACTIVE_USERNAME
    title = ACTIVE_TITLE

    try:
        if not target:
            raise ValueError("No destination channel is bound")

        if not 2 <= len(messages) <= 10:
            raise ValueError("Invalid user album size")

        if any(
            msg.chat_id != first.chat_id
            or msg.media_group_id != first.media_group_id
            or not isinstance(
                msg.forward_origin,
                (MessageOriginUser, MessageOriginHiddenUser),
            )
            for msg in messages
        ):
            raise ValueError("Inconsistent user album")

        message_ids = sorted(
            msg.message_id for msg in messages
        )

        if len(set(message_ids)) != len(messages):
            raise ValueError("Duplicate user album message IDs")

        copied = await bot.copy_messages(
            chat_id=target,
            from_chat_id=first.chat_id,
            message_ids=message_ids,
        )

    except Exception:
        log.exception("User album copy failed")
        await first.reply_text(
            "Album repost failed. "
            "Check the destination before retrying."
        )
        return

    if len(copied) != len(messages):
        log.warning(
            "Partial user album copy: %s of %s attachments",
            len(copied),
            len(messages),
        )
        await first.reply_text(
            f"Album incomplete: {len(copied)} of "
            f"{len(messages)} attachments copied. "
            "Check the destination before retrying."
        )
        return

    tag_added = not destination_username

    try:
        ordered = sorted(
            messages,
            key=lambda msg: msg.message_id,
        )

        if destination_username:
            for msg, sent in zip(ordered, copied):
                tag_added = await add_user_destination_tag(
                    msg, bot, target, destination_username,
                    title, sent.message_id,
                    copied[0].message_id,
                )

                if tag_added:
                    break

    except Exception:
        log.exception(
            "User album tag failed; album was published"
        )

    confirmation = (
        f"✓ Reposted album ({len(messages)} attachments)."
    )

    if not tag_added:
        confirmation += " Destination tag could not be added."

    await first.reply_text(confirmation)


async def publish_album(messages, bot):
    first = messages[0]

    if isinstance(
        first.forward_origin,
        (MessageOriginUser, MessageOriginHiddenUser),
    ):
        await publish_user_album(messages, bot)
        return

    target = ACTIVE_TARGET
    destination_username = ACTIVE_USERNAME
    title = ACTIVE_TITLE

    try:
        if not 2 <= len(messages) <= 10:
            raise ValueError(
                f"Incomplete or invalid album: {len(messages)} attachments"
            )

        captions = [
            album_caption(msg)
            for msg in messages
        ]

        attributed = False

        for index, msg in enumerate(messages):
            origin = msg.forward_origin
            source_username = (origin.chat.username or "").lower()

            if not source_username:
                break

            first_origin = first.forward_origin
            attribution = (
                f'🔗 <a href="https://t.me/{source_username}/'
                f'{first_origin.message_id}">'
                f'{escape(str(SOURCE_LABEL))}</a>'
            )

            candidate = "\n\n".join(
                part for part in (
                    captions[index],
                    attribution,
                ) if part
            )

            if caption_length(candidate) <= 1024:
                captions[index] = candidate
                attributed = True
                break

        if first.forward_origin.chat.username and not attributed:
            raise ValueError(
                "No album caption has room for source attribution"
            )

        if any(caption_length(c) > 1024 for c in captions):
            raise ValueError("Album caption exceeds Telegram limit")

        media = [
            make_album_media(msg, caption)
            for msg, caption in zip(messages, captions)
        ]

        types = {item.type for item in media}

        if not (
            types <= {"photo", "video"}
            or types == {"document"}
            or types == {"audio"}
        ):
            raise ValueError("Incompatible album attachment types")

        if not target:
            raise ValueError("No destination channel is bound")

        sent = await bot.send_media_group(
            chat_id=target,
            media=media,
        )

    except Exception:
        log.exception("Album repost failed")
        await first.reply_text(
            "Album repost failed. Check the destination before retrying."
        )
        return

    tag_failed = False

    if destination_username:
        try:
            label = CHANNEL_TAG or stylize(
                title or destination_username,
                CHANNEL_TAG_EMOJI,
            )

            permalink = (
                f"https://t.me/{destination_username}/{sent[0].message_id}"
            )

            tag = (
                f'<a href="{permalink}">'
                f'{html_escape(label)}</a>'
            )

            tag_added = False

            for index, caption in enumerate(captions):
                candidate = "\n".join(
                    part for part in (caption, tag) if part
                )

                if caption_length(candidate) > 1024:
                    continue

                await bot.edit_message_caption(
                    chat_id=target,
                    message_id=sent[index].message_id,
                    caption=candidate,
                    parse_mode=ParseMode.HTML,
                )

                tag_added = True
                break

            if not tag_added:
                raise ValueError(
                    "No album caption has room for destination tag"
                )

        except Exception:
            tag_failed = True
            log.exception(
                "Album tag edit failed; album was published"
            )

    confirmation = (
        f"✓ Reposted album ({len(messages)} attachments)."
    )

    if tag_failed:
        confirmation += " Destination tag could not be added."

    await first.reply_text(confirmation)


async def drain_albums(application):
    buffer = application.bot_data.get("album_buffer")
    if buffer is not None:
        await buffer.close()


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP_TEXT)


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if not is_admin(update.effective_user):
        return
    if ACTIVE_TARGET:
        await msg.reply_text(f"Currently posting to: {ACTIVE_TARGET}")
    else:
        await msg.reply_text("No channel bound. Use /join <@channel>.")


def albums_busy(context):
    buffer = context.application.bot_data.get("album_buffer")

    return buffer is not None and bool(
        buffer.pending or buffer.publishing
    )


async def cmd_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ACTIVE_TARGET, ACTIVE_USERNAME, ACTIVE_TITLE
    msg = update.effective_message
    if not is_admin(update.effective_user):
        return
    if not context.args:
        await msg.reply_text("Usage: /join <@channel or -100... id>")
        return

    # accept t.me/<user>, https://t.me/<user>, @user, user, or a -100... id
    raw = context.args[0].strip()
    url_match = re.match(r'(?:https?://)?(?:t|telegram)\.me/@?([\w]+)/?$', raw,
                         re.IGNORECASE)
    if url_match:
        target = "@" + url_match.group(1)
    elif raw.lstrip("-").isdigit():
        target = raw
    else:
        target = "@" + raw.lstrip("@")

    # 1) resolve the channel (works for public channels without membership)
    try:
        chat = await context.bot.get_chat(target)
    except Exception as e:                       # noqa: BLE001
        await msg.reply_text(
            f"Can't find {target}: {e}\n"
            "Double-check the @username or the -100... id."
        )
        return

    # 2) confirm the bot is an admin there with post rights
    try:
        me = await context.bot.get_me()
        member = await context.bot.get_chat_member(chat.id, me.id)
    except Exception:                            # noqa: BLE001
        await msg.reply_text(
            f"I found {chat.title or target}, but I'm not an admin there yet.\n\n"
            "In the channel: Administrators -> Add Admin -> pick me -> enable "
            "Post Messages, then /join again."
        )
        return

    can_post = getattr(member, "can_post_messages", None)
    if member.status != "administrator" or can_post is False:
        await msg.reply_text(
            f"I'm in {chat.title or target} but without post rights.\n"
            "Enable Post Messages for me in the channel admins, then /join again."
        )
        return

    if albums_busy(context):
        await msg.reply_text(
            "An album is being processed. "
            "Wait for completion before changing channels."
        )
        return

    try:
        save_state(chat.id, chat.username, chat.title)
    except OSError:
        log.exception("Destination state write failed")
        await msg.reply_text(
            "Could not save destination. Existing binding unchanged."
        )
        return

    ACTIVE_TARGET = chat.id
    ACTIVE_USERNAME = chat.username
    ACTIVE_TITLE = chat.title
    log.info("target set to %s (%s) by %s", chat.id, chat.title,
             update.effective_user.id)
    await msg.reply_text(f"\u2713 Now posting to {chat.title or target}.")


async def cmd_leave(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global ACTIVE_TARGET, ACTIVE_USERNAME, ACTIVE_TITLE
    msg = update.effective_message
    if not is_admin(update.effective_user):
        return
    if albums_busy(context):
        await msg.reply_text(
            "An album is being processed. "
            "Wait for completion before leaving."
        )
        return

    try:
        save_state(None)
    except OSError:
        log.exception("Destination state write failed")
        await msg.reply_text(
            "Could not save destination. Existing binding unchanged."
        )
        return

    ACTIVE_TARGET = ACTIVE_USERNAME = ACTIVE_TITLE = None
    log.info("target unbound by %s", update.effective_user.id)
    await msg.reply_text(
        "\u2713 Unbound. I won't post until you /join a channel again."
    )


async def handle_forward(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, user = update.effective_message, update.effective_user

    if not can_forward(user):
        return  # silently ignore strangers

    if not ACTIVE_TARGET:
        await msg.reply_text("No channel bound. Use /join <@channel> first.")
        return

    origin = msg.forward_origin
    if not isinstance(
        origin,
        (
            MessageOriginChannel,
            MessageOriginUser,
            MessageOriginHiddenUser,
        ),
    ):
        await msg.reply_text(
            "I can only repost messages forwarded "
            "from channels or individual users."
        )
        return

    if msg.media_group_id:
        buffer = context.application.bot_data["album_buffer"]
        accepted = buffer.add(msg, context.bot)

        if accepted is None:
            await msg.reply_text(
                "An album attachment arrived after collection closed. "
                "It was not posted separately. Check the destination "
                "before forwarding the complete album again."
            )

        return

    if isinstance(
        origin,
        (MessageOriginUser, MessageOriginHiddenUser),
    ):
        await publish_user_message(msg, context.bot)
        return

    src_user = (origin.chat.username or "").lower()
    src_id   = origin.message_id

    blocked = set(EXTRA_BLOCKED)
    if src_user:
        blocked.add(src_user)

    # body = text message OR media caption, as HTML so entities survive
    body = strip_self_links(msg.text_html or msg.caption_html or "", blocked)

    # source link to the original post (public source channels only); known upfront
    if src_user:
        source = f'\U0001F517 <a href="https://t.me/{src_user}/{src_id}">{SOURCE_LABEL}</a>'
    else:
        source = ""
    first = "\n\n".join(p for p in (body, source) if p)

    preview = LinkPreviewOptions(is_disabled=DISABLE_PREVIEWS)
    is_media = bool(msg.photo or msg.video or msg.animation or msg.document
                    or msg.audio or msg.voice)

    # ── step 1: send the post with body + Source (tag added once we know its id)
    try:
        if msg.photo:
            sent = await context.bot.send_photo(ACTIVE_TARGET, msg.photo[-1].file_id,
                                                caption=first or None, parse_mode=ParseMode.HTML)
        elif msg.video:
            sent = await context.bot.send_video(ACTIVE_TARGET, msg.video.file_id,
                                                caption=first or None, parse_mode=ParseMode.HTML)
        elif msg.animation:
            sent = await context.bot.send_animation(ACTIVE_TARGET, msg.animation.file_id,
                                                    caption=first or None, parse_mode=ParseMode.HTML)
        elif msg.document:
            sent = await context.bot.send_document(ACTIVE_TARGET, msg.document.file_id,
                                                   caption=first or None, parse_mode=ParseMode.HTML)
        elif msg.audio:
            sent = await context.bot.send_audio(ACTIVE_TARGET, msg.audio.file_id,
                                                caption=first or None, parse_mode=ParseMode.HTML)
        elif msg.voice:
            sent = await context.bot.send_voice(ACTIVE_TARGET, msg.voice.file_id,
                                                caption=first or None, parse_mode=ParseMode.HTML)
        elif first:
            sent = await context.bot.send_message(ACTIVE_TARGET, first,
                                                  parse_mode=ParseMode.HTML,
                                                  link_preview_options=preview)
        else:
            await msg.reply_text("Nothing to repost after cleaning.")
            return
    except Exception as e:                       # noqa: BLE001
        log.exception("repost failed")
        await msg.reply_text(f"Repost failed: {e}")
        return

    # ── step 2: build the channel tag linking to THIS post, and edit it in
    if ACTIVE_USERNAME:
        label = CHANNEL_TAG or stylize(ACTIVE_TITLE or ACTIVE_USERNAME, CHANNEL_TAG_EMOJI)
        permalink = f"https://t.me/{ACTIVE_USERNAME}/{sent.message_id}"
        tag = f'<a href="{permalink}">{html_escape(label)}</a>'
        footer = "\n".join(p for p in (source, tag) if p)
        tagged = "\n\n".join(p for p in (body, footer) if p)
        try:
            if is_media:
                await context.bot.edit_message_caption(
                    chat_id=ACTIVE_TARGET, message_id=sent.message_id,
                    caption=tagged, parse_mode=ParseMode.HTML)
            else:
                await context.bot.edit_message_text(
                    chat_id=ACTIVE_TARGET, message_id=sent.message_id,
                    text=tagged, parse_mode=ParseMode.HTML,
                    link_preview_options=preview)
        except Exception:                        # noqa: BLE001
            log.exception("tag edit failed (post is up without tag)")

    await msg.reply_text("\u2713 Reposted.")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("unhandled exception", exc_info=context.error)


def main() -> None:
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_stop(drain_albums)
        .build()
    )

    app.bot_data["album_buffer"] = AlbumBuffer(
        publish=publish_album,
        delay=ALBUM_DELAY,
    )
    app.add_error_handler(on_error)
    app.add_handler(CommandHandler("help", cmd_help, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("start", cmd_help, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("join", cmd_join, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("leave", cmd_leave, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("status", cmd_status, filters=filters.ChatType.PRIVATE))

    app.add_handler(MessageHandler(
        filters.FORWARDED & filters.ChatType.PRIVATE, handle_forward))
    log.info("forwardbot up; waiting for forwarded posts\u2026")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
