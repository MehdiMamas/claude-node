# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-11-30

First tagged release.

### Added
- Node installer (`node/install.sh`) and cloud-init user-data that turn stock Ubuntu Server LTS into an always-on Claude Code node (#9).
- Remote Control kept alive by a systemd user unit (#8).
- Optional self-hosted CI runner through gh-runners, as an unprivileged user (#10).
- USB autoinstall for spare PCs (#11) and a Raspberry Pi 4/5 guide (#12).
- Chrome and VNC step for the node installer (#17); Claude in Chrome blocked on nodes (#28).
- Needs-you board (#18) and the all-nodes board (#22).
- Profiles section in README and a profile check in CI (#21).
- Laptop hosting with `install.sh --hosting`: Coolify bound to the Tailscale IP, its proxy on loopback, a DOCKER-USER guard for ports 80/443, Cloudflare Tunnel, and a memory cap for runner jobs (#34).

### Security
- Repository health: OpenSSF Scorecard, Dependabot, CodeQL, security policy with private vulnerability reporting (#13, #19, #20).
- No fixed vulnerabilities in this release (0 security advisories).

[Unreleased]: https://github.com/MehdiMamas/claude-node/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/MehdiMamas/claude-node/releases/tag/v0.1.0
