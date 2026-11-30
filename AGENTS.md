# claude-node

A one-command setup that turns a plain Linux server (Ubuntu Server LTS, minimal) into an always-on Claude Code node: Claude Code, Remote Control kept alive, an optional self-hosted CI runner (gh-runners) for private repos. First target: Oracle Always Free (Ampere ARM). Also: Raspberry Pi, old PCs via a USB autoinstall, any Debian/Ubuntu box.

## Rules
- Base OS stays stock Ubuntu LTS (Server; the laptop adds stock `kubuntu-desktop`): no custom distro, no forked packages. Our layer goes on top with cloud-init (servers) and Ubuntu autoinstall (USB).
- Use maintained tools first (cloud-init, systemd, Tailscale, gh-runners over the official actions/runner); home-made code only for the gap, with the reason written in the issue.
- Security: no secrets in this repo or in cloud-init user-data; sign-ins happen on the node once. SSH by key only, Tailscale only, no public ports. Runner as an unprivileged user, private repos only.
- One Claude account per node owner; never rotate accounts to get around usage limits.
- Every change starts from an issue with a Plan; work in `.worktrees/<branch>`.
- Must work on arm64 and x86_64, including Raspberry Pi 4/5 (Ubuntu Server for Pi or Raspberry Pi OS, both Debian-family). Follow normal Linux conventions: systemd units, /etc and /opt layout, apt packages, FHS paths, no distro-specific hacks.
- Merge only in one command after the watch passes: `gh pr checks <n> --watch --fail-fast && gh pr merge <n> --squash`. A green report from earlier does not count: every push starts new checks (PR #22 was merged with install and boot still pending).
- Public repo: never post tailnet names (`*.ts.net`, machine names) in issues, PRs or commits; link canvases by the `http://127.0.0.1:7420/...` link and send the tailnet link privately (leaked twice on #31/#32, 2026-11-30).
- Public repo: anyone can contribute. Self-hosted runners never run this repo's CI (fork PRs could run code on them); CI uses GitHub-hosted runners.

## Layout (planned)
- `cloud-init/` user-data for Oracle and other clouds
- `autoinstall/` Ubuntu autoinstall for USB installs (`user-data-laptop`: laptop profile)
- `node/` scripts and systemd units installed on the node
- `docs/` how to add a node
