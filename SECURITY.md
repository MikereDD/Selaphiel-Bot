# Security Policy

## Supported status

Selaphiel is maintained on a best-effort basis. Security, privacy, and credential-handling issues
take priority over normal feature work.

## Reporting a vulnerability

Please do **not** open a public issue for suspected security problems.

1. Use GitHub private vulnerability reporting if it is enabled for the repository.
2. Otherwise contact the maintainer privately through GitHub.
3. Include a clear description, expected impact, reproduction steps, and sanitized logs if useful.

## Sensitive data guidance

Never commit:

- Telegram bot tokens
- private channel identifiers you do not want public
- personal user IDs you do not want public
- private runtime configuration
- logs containing message or account details

Keep the real `config/forwardbotrc.py` private and untracked.
