# Validated edgetunnel instances

Inventory for the e2e probe and for the subscription send-validate pipeline.
A node is `active` only after a real Xray VLESS/WS session reached Google;
the subscription round-trip is the removal authority.

Snapshot: **40 active nodes on 35 distinct workers**
(plus 1 known-dead).  Built from session history, published
`vless://` links, public subscriptions and daily GitHub/aggregator discovery.

| name | server | source | status |
|---|---|---|---|
| 6izx53eiuuzs-5041 | `6izx53eiuuzs.sandy-canyon-9143.workers.dev:443` | github:kort0881/sbornik-vless | active |
| broad-haze | `broad-haze-ac0b.papeto1615.workers.dev:443` | history+sub | active |
| c7zq8 | `c7zq8neuuycs.shahincrow05.workers.dev:443` | history | active |
| ccbduel | `ccbduel.pages.dev:443` | history+sub | active |
| cf090227 | `cf.090227.xyz:443` | history+sub | active |
| cfnode | `cfnode-11ivy8.pages.dev:443` | github-code-search | active |
| daqianz | `daqianz.liuwen.ccwu.cc:443` | history | active |
| dry-snow-82af-70bd | `dry-snow-82af.xncncnxnnsnz.workers.dev:8443` | github:kort0881/sbornik-vless | active |
| edge-relay | `edge-relay-c9db.edge-edge-relay-be8e.workers.dev:443` | github-code-search | active |
| farsnewsir | `farsnewsir.pages.dev:443` | history | active |
| fast-route-4aa49d--ac53 | `fast-route-4aa49d-gw.staging-api-05a87c.workers.dev:443` | github:Barabama/FreeNodes | active |
| fetu | `fetu-h75c.biso-8npjxp.workers.dev:443` | history | active |
| floral-grass | `floral-grass-aa1e.dianawpewpek1.workers.dev:2053` | github-code-search | active |
| floral-grass-aa1e-9047 | `floral-grass-aa1e.dianawpewpek1.workers.dev:8443` | github:Hidashimora/free-vpn-anti-rkn | active |
| floral-grass-aa1e-9047x | `floral-grass-aa1e.dianawpewpek1.workers.dev:2083` | github:Hidashimora/free-vpn-anti-rkn | active |
| free001 | `free001.kicklw.ccwu.cc:443` | history | **dead** |
| ipauto-edge | `ipauto-edge.pages.dev:443` | history+sub | active |
| jamph | `jamph131-1228.pages.dev:443` | history | active |
| k1zzty | `k1zztyenuvbs.awzh8gevukos.workers.dev:2096` | history+sub | active |
| k9-85j | `k9-85j.pages.dev:443` | github-code-search | active |
| meno-vmrb-e6de | `meno-vmrb.mobi-h9b3uq.workers.dev:443` | github:kort0881/sbornik-vless | active |
| mrbl69 | `14f7f5f0.mrbl69black.pages.dev:443` | github-code-search | active |
| mzm468gc | `sdf23g-billowing-moon-348e.mzm468gc.workers.dev:443` | history+sub | active |
| ooyxrsr | `ooyxrsr.pages.dev:443` | history | active |
| panel-silence-f32f | `panel-silence.oosadra09.workers.dev:8443` | github:kort0881/sbornik-vless | active |
| proxy-34l-40af | `proxy-34l.pages.dev:2087` | github:Barabama/FreeNodes | active |
| rtre | `f4mld9lth15fjp.rtre7431.workers.dev:443` | history | active |
| soki-pbvh-187e | `soki-pbvh.gizav-ya55m8.workers.dev:2053` | aggregator:All_Configs_Sub.txt | active |
| soki-pbvh-187ex | `soki-pbvh.gizav-ya55m8.workers.dev:443` | aggregator:All_Configs_Sub.txt | active |
| soki-pbvh-187exx | `soki-pbvh.gizav-ya55m8.workers.dev:2083` | aggregator:All_Configs_Sub.txt | active |
| soki-pbvh-187exxx | `soki-pbvh.gizav-ya55m8.workers.dev:2087` | aggregator:All_Configs_Sub.txt | active |
| spsudu | `spsudu.pages.dev:443` | history | active |
| stf839 | `stf839dvvyog9d2qa4-b8z6ahgn7b7qi.pages.dev:443` | github-code-search | active |
| v4-77j | `v4-77j.pages.dev:443` | history+sub | active |
| web-tomcat | `web-tomcat.pages.dev:443` | github-code-search | active |
| working-c9db | `working.betti1.workers.dev:2053` | github:kort0881/sbornik-vless | active |
| woxoda | `woxoda.pages.dev:443` | history+sub | active |
| xstack | `xstack.mahanfixe.workers.dev:443` | github-code-search | active |
| yamali | `yamali.pages.dev:443` | history+sub | active |
| yongge | `yongge-6io.pages.dev:443` | history | active |
| yunlw | `yunlw.kicklw.ccwu.cc:443` | history | active |

## Quality annotations

Poor tunnel quality is not grounds for removal: more independent sources are
better for coverage.  Such nodes stay `active` but carry a `note` in
`data/instances.json` so weighting code can deprioritize them.

| name | signal (Google tunnel run 47605490953) | stance |
|---|---|---|
| c7zq8 | send_cn 362/1277 = 28.35%; local recheck 2026-12-06: worker HTTP 429, 4/4 VLESS keys `000` | keep, deprioritize |
| broad-haze | clean 48.08%, dead 43.30% (553/1277) — highest probe failure in the inventory | keep, deprioritize |

## Pipeline

1. `scripts/discover_instances.py` collects Worker/Pages VLESS links, skipping
   the inventory and candidates tested in the last 14 days.
2. `scripts/verify_instances.py` opens every candidate with real Xray in
   parallel shards; a non-`000` Google code marks it alive.
3. `scripts/merge_instances.py` persists `data/instances.json`,
   `data/validated-instances.json` and `data/seen-candidates.json` to the
   `state` branch.  The next CN-pool run restores the validated subset.
4. `scripts/build_subscription.py` + `scripts/verify_subscription.py` do the
   base64 send -> receive -> probe round-trip and demote nodes that stopped
   carrying traffic.
