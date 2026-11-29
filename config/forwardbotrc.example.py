#!/usr/bin/env python3
# file:    forwardbotrc.example.py
# author:  Typezer∅
# version: 0.2.1
# desc:    Example configuration for Selaphiel. Copy this file to
#          config/forwardbotrc.py and keep the real config private.

# Telegram bot token from @BotFather
BOT_TOKEN = "PUT-YOUR-BOT-TOKEN-HERE"

# Where cleaned posts are sent. "@channelusername" or numeric -100... id.
# The bot must be an admin of this channel so it can post.
TARGET_CHANNEL = "@your_target_channel"

# User IDs allowed to feed the bot. Empty set = anyone may use it.
ALLOWED_USER_IDS = {123456789}

# Text of the appended attribution link.
SOURCE_LABEL = "Source"

# Suppress link previews on text posts for a cleaner aggregation look.
DISABLE_PREVIEWS = True

# Extra handles (no @) to always strip, beyond the auto-detected source channel.
# e.g. {"promohandle", "somespamchannel"}
EXTRA_BLOCKED = set()

# Seconds to wait for additional album attachments.
ALBUM_DELAY = 2.0

# Administrators authorized to change the destination.
# Replace the example ID with your Telegram user ID.
ADMIN_USERS = {123456789}

# Optional destination channel branding.
# Empty text generates branding from the channel title.
CHANNEL_TAG = ""
CHANNEL_TAG_EMOJI = "🤖"

# Optional override for persistent destination state.
# STATE_FILE = "/path/to/forwardbot.state.json"
