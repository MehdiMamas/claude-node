"""Static checks for the hosting step (Coolify does not run for real in CI)."""
import re
import unittest
from pathlib import Path

NODE = Path(__file__).resolve().parent.parent / "node"


class Hosting(unittest.TestCase):
    def test_no_script_binds_0_0_0_0(self):
        for f in NODE.glob("*.sh"):
            text = f.read_text()
            self.assertNotIn("0.0.0.0", text, f.name)
            # a published port must name an address: "$TS_IP:8000:8080", never "8000:8080"
            self.assertIsNone(re.search(r'^\s*-\s*["\']\d+:\d+', text, re.M), f.name)

    def test_coolify_ports_use_tailscale_ip(self):
        text = (NODE / "hosting.sh").read_text()
        for p in ("8000:8080", "6001:6001", "6002:6002"):
            self.assertIn(f'"$TS_IP:{p}"', text)

    def test_no_token_in_repo_script(self):
        text = (NODE / "hosting.sh").read_text()
        self.assertIn("--token-file", text)
        self.assertNotIn("--token ", text)
        self.assertIsNone(re.search(r"eyJ[A-Za-z0-9]{20,}", text))

    def test_runner_cap(self):
        self.assertIn("MemoryMax=6G", (NODE / "runners-slice.conf").read_text())
        self.assertIn("runners-slice.conf", (NODE / "runner.sh").read_text())

    def test_proxy_binds_loopback(self):
        text = (NODE / "hosting.sh").read_text()
        for p in ("80:80", "443:443", "443:443/udp"):
            self.assertIn(f"'127.0.0.1:{p}'", text)
        self.assertIn("/data/coolify/proxy/docker-compose.yml", text)
        # written before the installer runs
        self.assertLess(text.index("PROXY_FILE\" ]"), text.index("AUTOUPDATE=false bash"))

    def test_docker_user_guard(self):
        guard = (NODE / "docker-ports-guard.sh").read_text()
        self.assertIn("DOCKER-USER", guard)
        self.assertIn("PORTS=(80 443)", guard)
        self.assertIn("for iface in lo tailscale0", guard)
        self.assertIn("--ctstate DNAT", guard)  # never matches container egress
        self.assertIn("-j DROP", guard)
        self.assertIn("-j RETURN", guard)
        self.assertIn('-C DOCKER-USER', guard)  # idempotent: checks before inserting
        text = (NODE / "hosting.sh").read_text()
        self.assertIn("After=docker.service", text)
        self.assertIn("Type=oneshot", text)
        self.assertIn("enable docker-ports-guard", text)
        self.assertIn("After=tailscaled.service", text)

    def test_upgrade_and_key_refresh(self):
        text = (NODE / "hosting.sh").read_text()
        self.assertIn('"$running" != "$COOLIFY_VERSION"', text)
        self.assertNotIn("if [ ! -s /usr/share/keyrings/cloudflare-main.gpg", text)

    def test_flag_wired(self):
        text = (NODE / "install.sh").read_text()
        self.assertIn("--hosting)", text)
        self.assertIn("hosting.sh", text)


if __name__ == "__main__":
    unittest.main()
