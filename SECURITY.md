# Security policy

## Supported versions

Security fixes go into the latest release. Run the newest `ghcr.io/nace-ai/open-webui-nace` tag.

## Reporting a vulnerability

Please don't open a public issue for a security problem. Report it privately instead:

- through GitHub: **Security › Report a vulnerability** on this repository, or
- by email to hello@nace.ai, with "Security: open-webui-nace" in the subject.

Include the adapter version, how to reproduce the problem with synthetic files, and what an attacker could do with
it. Never send a real API key, customer documents or other personal data; if a key may have been exposed, revoke it
at [console.nace.ai](https://console.nace.ai) first.

We'll acknowledge your report within three business days, keep you updated while we work on a fix, and credit you in
the release notes if you'd like.

## Scope

In scope: this adapter's code, its container image and the example configuration. Problems in Open WebUI itself go
to [Open WebUI's security policy](https://github.com/open-webui/open-webui/security); problems in the Nace API or
console can be sent through the same channels above.
