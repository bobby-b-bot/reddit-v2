# Security policy

## Reporting a vulnerability

Please **don't open a public issue** for a security problem. Report it privately instead: open this repo's **Security** tab and click **Report a vulnerability**. Only the maintainers can see the report.

Useful details: what the problem is, how to reproduce it, and what someone could do with it.

## Supported versions

Only the latest release gets security fixes: see the repo's **Releases** page.

## Keeping your bot safe

- Never commit `.env` or post Reddit credentials or passwords in issues or logs. If one leaks, change it right away.
- Set `WEB_UI_PASSWORD`, and don't expose the control panel to the internet without HTTPS in front of it.
