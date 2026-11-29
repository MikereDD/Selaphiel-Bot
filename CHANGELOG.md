# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.1] - Pending release

### Added
- Native forwarding support for individual Telegram users.
- Support for hidden user forwarding identities.
- Native single-message and grouped-album copying.
- Clickable destination branding for user forwards.
- Twenty-six dedicated user-forwarding regression tests.

### Changed
- User forwards retain destination branding without Source attribution.
- Original user content bypasses source-link filtering.
- Original text and caption entities are preserved when branding is added.
- Updated bot help to describe both forwarding modes.

### Reliability
- User albums are collected using incoming message IDs.
- Partial album copies are reported without automatic retry.
- UTF-16 entity offsets account for emoji characters.
- Full captions and text are never truncated for branding.
- Failed branding edits do not cause duplicate publication.
- Existing authorization and destination safeguards retained.
- All 87 automated regression tests passed.

## [0.2.0] - 2026-11-28

### Added
- Telegram media-group preservation through send_media_group().
- Asynchronous album collection with configurable inactivity window.
- Photo, video, mixed photo/video, document, and audio album support.
- Original attachment ordering and caption preservation.
- One Source attribution link and repost confirmation per album.
- Duplicate suppression and bounded album identifier retention.
- Late-attachment notifications.
- Caption-length and attachment compatibility validation.
- Graceful album task draining during normal application shutdown.
- Automated regression suite covering 61 test cases.

### Changed
- Prepared Selaphiel for a standalone public GitHub repository.
- Added standalone-safe configuration loading with `SELAPHIEL_CONFIG` support.
- Moved the checked-in example configuration under `config/`.
- Added README, security, attribution, and controlled Typezer∅ licensing documentation.
- Added Selaphiel project artwork to the repository presentation.

### Restored
- Existing production administrative commands.
- Administrator and forwarder authorization.
- Dynamic destination binding and persistent destination state.
- Centralized runtime configuration compatibility.
- Destination channel branding and post permalinks.
- Production error handling.

### Security
- Suppressed HTTP client request logging to reduce Telegram bot-token exposure.

### Improved
- Atomic destination state writes.
- Existing destination retained on state-write failure.
- Destination changes blocked during album processing.
- One destination branding link per album.

### Fixed
- Forwarded media groups no longer repost each attachment independently
  when collected within the configured album window.

### Known limitations
- Album completion is inferred using an inactivity window.
- Late attachments cannot automatically join an already published album.
- Duplicate protection is process-local and does not survive restarts.
- Ambiguous publication failures require manual destination verification.

## [0.1.0] - 2026-06-24

### Added
- Initial release (internal name: Selaphiel).
- Forward a public channel post to the bot in a private chat; it reposts a
  cleaned copy to the target channel.
- **Attribution stripping** -- the post is reconstructed, so the "Forwarded from"
  header never appears.
- **Self-link removal** -- links, `@mentions`, and `tg://` deep-links pointing at
  the source channel are stripped; all other links are preserved.
- **Source link** to the original post, appended for public source channels.
- Allow-list of user IDs permitted to feed the bot (`ALLOWED_USER_IDS`).
- `EXTRA_BLOCKED` list to strip additional handles beyond the source channel.
- Post types supported: text, photo, video, animation, document, audio, voice.
- Configuration split into `forwardbotrc.py`.

### Known limitations
- Multi-photo albums repost as individual messages.
