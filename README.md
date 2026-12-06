# ci-netlab

Remote-controlled network lab running on GitHub Actions (the same environment as the CI jobs).

Purpose: test `Xiaobei09/proxyip` **relay IPs used via force-resolve** (`--connect-to` / hosts + SNI),
not HTTP CONNECT proxies, and measure whether an OpenCode free-tier quota is available on the
relay's egress IP.

## Usage

Every workflow is manual (`workflow_dispatch`); nothing runs on a schedule or
on push.  The production sweep, instance discovery and subscription
send-validate pipeline now run together in PCB's public `cn-e2e.yml`.  This
repo keeps the legacy lab workflows for experiments only.

```bash
# 1) probe relays: connectivity + real egress IP (entry -> exit mapping)
gh workflow run lab.yml -R Xiaobei09/ci-netlab -f mode=probe -f count=12 -f source=all.txt

# 2) quota test through one relay (blank relay = auto-pick)
gh workflow run lab.yml -R Xiaobei09/ci-netlab -f mode=quota -f relay=1.2.3.4:443

# 3) arbitrary shell in the CI environment
gh workflow run lab.yml -R Xiaobei09/ci-netlab -f mode=shell -f command='uname -a; curl -sS https://icanhazip.com'

# watch / read logs
gh run list -R Xiaobei09/ci-netlab -L 3
gh run watch -R Xiaobei09/ci-netlab <run-id>
gh run view -R Xiaobei09/ci-netlab <run-id> --log
```

## How quota mode works

1. Install OpenCode 2 (`https://opencode.ai/v2/install`), same as production CI.
2. Force-resolve `opencode.ai` to the relay:
   - port 443: append `<ip> opencode.ai` to `/etc/hosts`;
   - other CF edge ports (2053/2083/2087/2096/8443): local TCP forwarder `127.0.0.1:443 -> ip:port`
     plus `127.0.0.1 opencode.ai` in `/etc/hosts`.
3. Run the real client: `opencode run --standalone --model opencode/big-pickle "hi"`.
4. Classify the result: `SUCCESS` / `LIMITED` (FreeUsageLimitError) / `ERROR`.

Note: `proxyip` entries are **relay/SNI IPs** (non-CF ASN + Cloudflare edge ports), so `curl -x`
(CONNECT) is the wrong test and reports 0 usable — use `--connect-to` or hosts-based force-resolve.

## Edgetunnel instance inventory (state branch)

The lab workflows still share a historical inventory on the `state` branch,
but production no longer reads it.  PCB's `cn-e2e.yml` owns the live inventory
under `quality/edgetunnel/` on its own `data` branch.

| workflow | role |
|---|---|
| `discover-edgetunnel.yml` | manual: GitHub code/repo search + public subscription aggregators → parallel Xray verify (4 shards) → legacy `state` update |
| `cn-e2e.yml` | manual: full CN-pool probe + subscription send-validate, legacy `state` update |

State files:

- `data/instances.json` — full inventory (`active` / `dead`), never loses known workers
- `data/validated-instances.json` — active subset, what probes actually consume
- `data/seen-candidates.json` — recently tested candidates (discovery skips 14 days; entries are pruned after the same 14 days, capped at 5000)
- `data/quality/google.tunnel.json` — latest e2e tunnel verdict sidecar
  (`cn-e2e.yml` merge writes it; `scripts/export_google_tunnel.py` rebuilds it
  from shard JSONL). Import it into PCB with `scripts/import_google_tunnel.py`
  so `all.json` can join the `tunnel` layer into `send_cn`.

The same three JSON files under `data/` on `main` are a **bootstrap fallback**:
the CN e2e job uses them only when fetching the `state` branch fails. Discovery
does not update them, so they can lag the state branch; treat `state` as the
only source of truth.

```bash
# discover + verify + persist (defaults: 5 search pages, 3 keys, custom domains on)
gh workflow run discover-edgetunnel.yml -R Xiaobei09/ci-netlab --ref main -f pages=5 -f threads=6 -f keys=3

# full pool e2e (uses state/data/validated-instances.json automatically)
gh workflow run cn-e2e.yml -R Xiaobei09/ci-netlab --ref main \
  -f source='https://raw.githubusercontent.com/Xiaobei09/proxyip/c00b4b04a8601f01f27422e5b1a85efeea2c3901/data/valid/all_cn.txt' \
  -f shards=10 -f threads=6 -f mode=entry -f limit=0 -f trace=1
```

A worker is `active` only after a real VLESS/WS Xray session reaches Google and
returns a non-`000` HTTP code. The subscription round-trip (build → base64 →
decode → probe) is the removal authority: discovery never demotes an active
worker on a single pool-key failure.
