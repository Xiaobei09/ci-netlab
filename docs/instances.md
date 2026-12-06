# Validated edgetunnel instances

Inventory for the e2e probe and for the subscription send-validate pipeline.
A node is `active` only after a real Xray VLESS/WS session reached Google **and**
survived the subscription round-trip (build -> base64 -> decode -> probe).

Last full subscription verification: **2026-12-06T03:06:17Z**, **27/27 valid**
(Google 200, YouTube `generate_204` 204 for every node).

Re-verify locally:

    python3 scripts/build_subscription.py --instances data/instances.json --out-dir dist
    python3 scripts/verify_subscription.py --sub dist/sub-base64.txt --xray /tmp/xray/xray

| name | server | verified via | status |
|---|---|---|---|
| broad-haze | `broad-haze-ac0b.papeto1615.workers.dev:443` | subscription | active |
| c7zq8 | `c7zq8neuuycs.shahincrow05.workers.dev:443` | subscription | active |
| ccbduel | `ccbduel.pages.dev:443` | subscription | active |
| cf090227 | `cf.090227.xyz:443` | subscription | active |
| cfnode | `cfnode-11ivy8.pages.dev:443` | subscription | active |
| daqianz | `daqianz.liuwen.ccwu.cc:443` | subscription | active |
| edge-relay | `edge-relay-c9db.edge-edge-relay-be8e.workers.dev:443` | subscription | active |
| farsnewsir | `farsnewsir.pages.dev:443` | subscription | active |
| fetu | `fetu-h75c.biso-8npjxp.workers.dev:443` | subscription | active |
| floral-grass | `floral-grass-aa1e.dianawpewpek1.workers.dev:2053` | subscription | active |
| free001 | `free001.kicklw.ccwu.cc:443` | subscription | **dead** |
| ipauto-edge | `ipauto-edge.pages.dev:443` | subscription | active |
| jamph | `jamph131-1228.pages.dev:443` | subscription | active |
| k1zzty | `k1zztyenuvbs.awzh8gevukos.workers.dev:2096` | subscription | active |
| k9-85j | `k9-85j.pages.dev:443` | subscription | active |
| mrbl69 | `14f7f5f0.mrbl69black.pages.dev:443` | subscription | active |
| mzm468gc | `sdf23g-billowing-moon-348e.mzm468gc.workers.dev:443` | subscription | active |
| ooyxrsr | `ooyxrsr.pages.dev:443` | subscription | active |
| rtre | `f4mld9lth15fjp.rtre7431.workers.dev:443` | subscription | active |
| spsudu | `spsudu.pages.dev:443` | subscription | active |
| stf839 | `stf839dvvyog9d2qa4-b8z6ahgn7b7qi.pages.dev:443` | subscription | active |
| v4-77j | `v4-77j.pages.dev:443` | subscription | active |
| web-tomcat | `web-tomcat.pages.dev:443` | subscription | active |
| woxoda | `woxoda.pages.dev:443` | subscription | active |
| xstack | `xstack.mahanfixe.workers.dev:443` | subscription | active |
| yamali | `yamali.pages.dev:443` | subscription | active |
| yongge | `yongge-6io.pages.dev:443` | subscription | active |
| yunlw | `yunlw.kicklw.ccwu.cc:443` | subscription | active |

`free001` is kept for reference but dead (direct and entry probes both time out),
so it is excluded from both `status=active` and the generated subscription.

## Pipeline

1. `scripts/build_subscription.py` reads `data/instances.json` and writes a
   base64 VLESS subscription (`dist/sub-*.txt`).
2. The workflow uploads it (outbox), downloads it back (inbox) and runs
   `scripts/verify_subscription.py`, which opens every node with Xray and
   probes Google + YouTube `generate_204`.
3. `data/validated-instances.json` (committed, and refreshed on the `state`
   branch by CI) is what the next probe / send-to-China run consumes, so a dead
   worker is dropped instead of being retried forever.
