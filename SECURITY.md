# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability (such as path traversal, SSRF, or unsafe file handling), please report it privately via GitHub Security Advisories or by emailing `hirthikbalaji2006@gmail.com` instead of opening a public issue.

## Security Design Notes

- **Host Allowlist**: Page fetches only allow `www.masstamilan.dev` and `masstamilan.dev` (`https`/`http` normalized to `https`).
- **Safe File Writes**: Downloaded filenames are sanitized against path separators and invalid characters, validated to stay inside the target `output_dir`, and streamed to `.part` temporary files before atomic rename.
- **Anti-Bot Compliance**: If an upstream endpoint returns a Cloudflare challenge, the client raises `CloudflareChallengeError` cleanly rather than attempting to bypass anti-bot protections.
