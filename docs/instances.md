# Validated edgetunnel instances

Inventory for the e2e probe and for the subscription send-validate pipeline.
A node is `active` only after a real Xray VLESS/WS session reached Google;
the subscription round-trip is the removal authority.

Snapshot: **52 active nodes on 40 distinct workers**
(plus 7 known-dead).  Built from session history, published
`vless://` links, public subscriptions and GitHub/aggregator discovery.
This is the legacy lab snapshot; production inventory lives in PCB under
`quality/edgetunnel/`.
Nine of the 52 rows are different UUID credentials for the same
`8n9qi6t-owl…workers.dev` deployment; the node count follows the stored
identity `(endpoint, uuid, path)`, while the worker count is host-based.

| name | server | source | status |
|---|---|---|---|
| 103-3930 | `103.201.130.126:443` → `tt-9nz.pages.dev` | github:curzydj8/v2ray-confighub | active |
| 104-5041 | `104.20.45.141:443` → `razk50e1uvss.amirhoseyn-meshki.workers.dev` | github:Hidashimora/free-vpn-anti-rkn | active |
| 104-5f4e | `104.20.0.89:2053` → `farsnewsir.pages.dev` | aggregator:All_Configs_Sub.txt | active |
| 104-8895 | `104.18.40.171:443` → `wallweb-boi.pages.dev` | github:Hidashimora/free-vpn-anti-rkn | active |
| 116-0027 | `116.204.164.27:7443` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Argh73/VpnConfigCollector | active |
| 116-0bae | `116.204.164.17:7443` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:kort0881/sbornik-vless | active |
| 116-dcd0 | `116.204.164.30:7443` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Argh73/VpnConfigCollector | active |
| 128-87e7 | `128.241.25.215:30036` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Hidashimora/free-vpn-anti-rkn | active |
| 146-d38f | `146.190.124.36:74` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:hee1310/ZnJlZW5vZGVz | active |
| 172-4370 | `172.67.157.34:80` → `worker-raspy-brook-56e8.c6fdd365ba5e8d.workers.Dev` | github:w1770946466/Auto_proxy | active |
| 188-5f4e | `188.114.98.0:443` → `farsnewsir.pages.dev` | aggregator:All_Configs_Sub.txt | active |
| 193-573b | `193.29.225.249:4443` → `o-85ley6knn8ut.6nvkygqh144t7xtdyvh0y3o4gzo3ujhnk8n.workers.dev` | github:kort0881/sbornik-vless | active |
| 2-4872 | `2.26.91.98:1443` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:kort0881/sbornik-vless | active |
| 45-e46a | `45.147.44.110:8082` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Argh73/VpnConfigCollector | active |
| 6izx53eiuuzs-5041 | `6izx53eiuuzs.sandy-canyon-9143.workers.dev:443` | github:kort0881/sbornik-vless | active |
| 79-f346 | `79.137.199.52:21` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Hidashimora/free-vpn-anti-rkn | active |
| 84-dc83 | `84.22.150.239:444` → `8n9qi6t-owl.gevc9s4n60cc3wzcmwhjyezydpmbchocxp.workers.dev` | github:Argh73/VpnConfigCollector | active |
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
| panel-silence-f32f | `panel-silence.oosadra09.workers.dev:8443` | github:kort0881/sbornik-vless | **dead** |
| panel-silence-f815 | `panel-silence.snqko10.workers.dev:2053` | github:kort0881/sbornik-vless | active |
| proxy-34l-40af | `proxy-34l.pages.dev:2087` | github:Barabama/FreeNodes | active |
| rtre | `f4mld9lth15fjp.rtre7431.workers.dev:443` | history | active |
| soki-pbvh-187e | `soki-pbvh.gizav-ya55m8.workers.dev:2053` | aggregator:All_Configs_Sub.txt | **dead** |
| soki-pbvh-187ex | `soki-pbvh.gizav-ya55m8.workers.dev:443` | aggregator:All_Configs_Sub.txt | **dead** |
| soki-pbvh-187exx | `soki-pbvh.gizav-ya55m8.workers.dev:2083` | aggregator:All_Configs_Sub.txt | **dead** |
| soki-pbvh-187exxx | `soki-pbvh.gizav-ya55m8.workers.dev:2087` | aggregator:All_Configs_Sub.txt | **dead** |
| spsudu | `spsudu.pages.dev:443` | history | active |
| stf839 | `stf839dvvyog9d2qa4-b8z6ahgn7b7qi.pages.dev:443` | github-code-search | active |
| v4-77j | `v4-77j.pages.dev:443` | history+sub | active |
| web-tomcat | `web-tomcat.pages.dev:443` | github-code-search | active |
| working-c9db | `working.betti1.workers.dev:2053` | github:kort0881/sbornik-vless | **dead** |
| woxoda | `woxoda.pages.dev:443` | history+sub | active |
| www-ec23 | `www.speedtest.net:443` → `wallweb4.pages.dev` | github:Hidashimora/free-vpn-anti-rkn | active |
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

## Discovery scope

`scripts/discover_instances.py` ran daily at `21:23Z` until 2026-12-06; the
production copy now runs inside PCB's `cn-e2e.yml`.  It combines three
sources:

- GitHub code search: 12 fingerprint queries (8 broad + 4 quoted narrow), up to
  5 pages each; an empty page is retried twice (15s/30s).  `total_count` from
  the same response says whether the page was expected, so a transient empty
  page no longer ends the query; the page is retried in a bounded second pass
  (at most 12 pages).
- GitHub repository search: 4 queries, first 120 repos; each tree is enumerated
  and the best 20 files per repo are fetched, plus `README.md`.
- Six live public aggregators (the other six in the old list returned `0B`).

The first successful run (`47605492581`) fetched 493 files, produced 222 new
candidates, and verified **1 alive (0.45%)**.  A scope audit measured what the
old settings missed: 3-page code search added 91 candidates (80 distinct
workers), a 91-repo tree census added 196 (176 distinct), and the union of the
three experiments was 509 rows / 423 distinct workers / 420 not in inventory.
Three active nodes use custom domains, which the old suffix-only filter could
not see at all.

The current budget is up to 5 code-search pages per query (12 queries), 120
repository trees at 20 files each, 2000 code-search files plus 1200 tree files,
and four verification shards.  Per-query hits are round-robined before the
2000-row cap, so a broad query cannot starve the later fingerprints.  Code
search has a 30-minute wall-clock budget (`--code-budget`); when it is
exhausted the remaining queries are skipped and the job still uploads partial
candidates, so flaky search responses cannot consume the whole 45-minute job.
Queries that still return zero after the first pass get one second pass after
a 30-second cool-down, because the CI failures are random and often clear.
The second pass also retries individual pages that came back empty even though
`total_count` said they existed, including pages missed while re-running a
zero-yield query.  Run `47651116607` exposed that loss mode:
three queries stopped at exactly 100 files and one at 300, and a later check of
the first query's page 4 returned another 100 items (`total_count` 32608).
Three quoted queries that saw 0 had totals of 55, 1006 and 18048 when checked
later, confirming that the empty pages were transient.  Recovery is capped at 12 pages and 900
seconds; run `47660009229` showed a 480-second cap ending the second pass after
eight of ten re-runs, before the page-retry pass could run.  Run `47666023108`
confirmed the wider window reaches the page pass, but eleven empty-query
re-runs consumed 801 of the 900 seconds, so only three of twelve pages were
retried (page 3 recovered 100 files).  The page pass now runs first: a page
inside `total_count` is a near-certain recovery, while a query re-run is
speculative.  Empty-query re-runs spend the remaining window; pages deeper
than the first that fail during a re-run stay eligible, while page 1 does not
because the re-run just retried it inline.  The 30-minute code
budget still leaves room for the tree census and the 45-minute job timeout.
Fresh candidates are ranked before verification
by direct Worker name, cross-source/front-IP repetition, edgetunnel path hints,
and repository push age.  Code-search hits carry no push date, so the repos
behind the fetched files get one metadata lookup each (at most 300), which
keeps the extra core API calls well under the hourly token limit.  The top 3000
are verified with a 600-per-source cap;
deferred rows stay unseen and are ranked again on a later run, so one stale
aggregator cannot consume the whole probe budget.  The scheduled run tries two
pool keys per candidate; a manual dispatch defaults to three.  Pass `-f keys=N`
to override.  Verification identity is the VLESS
request actually dialled: `(host/sni endpoint, uuid, path)`.  A Worker published
behind several front IPs or edge ports is verified once, and a direct
`*.workers.dev` name is preferred over a random front IP.  Inventory and
`seen-candidates.json` matching is coarser: every `server`/`host`/`sni` alias of
the same UUID is skipped, so a front-IP row cannot re-test a Worker already
stored under its direct name, and a failed row is skipped under every alias.
The inventory key is `(server, port, uuid)`; path variants are verified
separately but collapse to one stored row, and the seen list also ignores the
path.  Each distinct path still gets its own `candidates.json` id, so shard
assignment and the verified artifacts can tell the routes apart.  Candidates
present in the inventory or tested within 14 days are skipped, so each run
spends its probe budget on genuinely new nodes.  The merge keeps at most 5000
`seen` rows and evicts the oldest first, so at the current discovery volume the
effective retention is a few runs rather than the full 14 days; evicted rows
are retested on a later run.  After run `47666023108` the 4853 rows span only
03:22-15:56Z, so retention is under a day.  A larger cap trades
`state`-branch size for fewer repeat probes.  `candidates.json` records
`source_stats.code_query_files` (per-query hit counts) and the code/tree/fetched
file totals, so query yield can be audited across runs without reading CI logs.

### Source audit (R2283)

| source | change | evidence | decision |
|---|---|---|---|
| Code search, quoted `vless://` forms | restored 4, removed 3 | run `47602396614` returned 56-100 files for `"cfnew"`, `"edgetunnel"`, `"ed=2560"` and `"proxyip"`; run `47605492581` returned 0 for every query that minute (transient empty pages). `workers.dev`, `pages.dev` and `edgetunnel 订阅` were 0 in both runs | keep the four productive forms; empty pages are retried twice |
| Code search, plain forms (`"cfnew"`, `vless workers.dev`, `vless pages.dev`, `"edgetunnel"`, `"ed=2560"`) | added/replaced 5 queries | `vless pages.dev` returned 200 files in run `47643918140`; zeros in that run were the same transient empty-page pattern | keep |
| Repository tree enumeration | added | 60 repos produced 145 candidate files in run `47643918140`; replaces 7 hard-coded paths | keep |
| Aggregators `Epodonios`, `mfuu`, `aiboboxx`, `soroushmirzaei`, `Mahdi0024`, `vveg26` | removed 6 URLs | `0B`/404 response on 2026-12-06 (deleted/renamed repos) | dead, don't retry |
| Aggregators `barry-far`, `Pawdroid`, `ripaojiedian`, `ALIILAPRO`, `ermaozi`, `ts-sf` | kept 6 URLs | all HTTP 200 on 2026-12-06; mostly IP entries, few Worker links | keep as cheap breadth check |
| Custom-domain frontends | added | 3 active nodes use custom domains with a CF `sni`/`host` | keep |
| Seen-candidate TTL | fixed | `last_test` is ISO-8601, but the loader called `float()` on it, so "recently tested" was always 0 and every run re-probed known-dead candidates; parsing both ISO and numeric exposes 2742 skip identities on the current state | 14-day skip now works |

A single zero-result code-search run is not enough to retire a query: GitHub
search results vary between runs.  Run `47605492581` is the cautionary
example — every query returned 0 that minute, yet run `47602396614` had
returned 56-100 files for four quoted forms.  The first audit treated that
single zero as proof the scheme was tokenized away and removed productive
queries.  The four are restored, and a zero page is now retried twice before it
counts.  Removal still requires repeated zero yield or a
hard failure (dead URL, `0B`, invalid scheme).

Run `47649921354` (discover only, canceled before verify) shows the cost of
the TTL bug: it selected 1844 rows, and 1158 of them (63%) already had a
same-day `seen` record.  The next run is the first one that can spend its
verify budget only on genuinely untested candidates.

#### Measured yield

Run `47644237393` (2026-12-06, the first run with the widened scope) verified
2524 fresh rows and found **7 alive routes (0.28%) across 5 distinct Worker
hostnames**.
The run had already started when the endpoint-dedupe fix landed, so it spent
the old budget; a post-hoc dedupe of the same rows gives 1214 distinct probes,
and all seven alive rows map to a probe that survives it.  The fix therefore
halves probe spend without losing a find.

| source | raw links | fresh rows | distinct probes | alive |
|---|---:|---:|---:|---:|
| `coldwater-10/V2ray-Config` (tree) | 4473 | 2016 | 837 | 0 |
| `Hidashimora/free-vpn-anti-rkn` (tree) | 238 | 182 | 158 | 2 |
| `kort0881/sbornik-vless` (tree) | 45 | 44 | 24 | 3 |
| `vien97/Hi` (tree) | 86 | 68 | 43 | 0 |
| `All_Configs_Sub.txt` (aggregator) | 85 | 54 | 37 | 2 |
| other 15 sources | 287 | 160 | 115 | 0 |
| **total** | **5214** | **2524** | **1214** | **7** |

The raw-to-fresh gap is duplicate links; the fresh-to-probe gap is the
endpoint identity (one Worker behind many front IPs).  `coldwater-10` supplied
69% of the distinct probes for zero finds.  One zero run is not enough to
retire a source, so it stays; if the next run repeats the pattern, cap it
rather than drop it.

Run `47651116607` was the first with the seen-TTL fix and did not need the
600-per-source cap:

```text
scanned       11921
unique workers 3335
skipped_known    36
skipped_seen   1696   # was 0 before 8ed81c3
fresh          1603
deferred          0
selected       1603
```

It verified **10 alive routes (0.62%)**, 2.2× the previous run's 0.28%: three
new Worker hostnames (`tt-9nz.pages.dev`, `wallweb4.pages.dev`,
`worker-raspy-brook…workers.dev`) plus seven more UUID credentials on the
already-known `8n9qi6t-owl…workers.dev` deployment.  The merged state is 59
inventory rows: 52 active / 7 dead, 40 distinct worker hosts, 4318 `seen`
entries.

| source | fresh rows | alive |
|---|---:|---:|
| `Supprise0901/fetchNodes` | 369 | 0 |
| `Argh73/VpnConfigCollector` | 222 | 4 |
| `kofukuDESU/IPextract` | 131 | 0 |
| `vpnineh/v1` | 102 | 0 |
| `hee1310/ZnJlZW5vZGVz` | 94 | 1 |
| `Hidashimora/free-vpn-anti-rkn` | 92 | 3 |
| `pie-with-jam/PulseProxy` | 83 | 0 |
| other 42 sources | 510 | 2 |
| **total** | **1603** | **10** |

`Supprise0901/fetchNodes` is the new zero-yield volume source (23% of fresh
rows); like `coldwater-10`, one zero run does not justify removal, so it stays
and is capped if the next run repeats.  The broad aggregators that dominate
row counts are mostly dead configs; the finds again came from smaller, more
focused repositories.

Run `47660009229` (14:18Z) was the first to use the `total_count` paging loop
(`706399d`); the last-page and re-run recovery fixes (`a909aba`, `7b6f14d`)
landed after the run was dispatched.  It scanned 11045 links into 3376 distinct
workers; 45 were already in the inventory and 2903 were skipped as recently
tested, leaving 428 fresh rows.  All 428 were verified and none survived, so
the inventory stayed at 59 rows / 52 active / 40 worker hosts while `seen`
grew from 4318 to 4724.

```text
scanned       11045
unique workers 3376
skipped_known    45
skipped_seen   2903
fresh           428
selected        428
```

The zero result was dominated by candidate quality rather than verification
failure: the four shards tested 117/100/110/101 rows, and each shard's key
list contained at least one key that had answered for a known-alive worker
earlier that day (shards 0-2 had two).  The fresh pool was mostly sources that
had already produced zero alive rows (`kofukuDESU/IPextract` 91, `vpnineh/v1`
47, `vpnineh/v2` 25, `dimensionconnex` 19, `Supprise0901` 12), while the
historically productive `Argh73`/`Hidashimora`/`hee1310` supplied only 28 rows.

GitHub code search was heavily throttled that hour: 10 of 12 queries returned
zero even after the two inline retries.  `"proxyip" "workers.dev"` returned
200 files and `"cfnew"` returned 500; the second pass recovered another 500
from `vless pages.dev`.  The 480-second retry cap then stopped the second pass
after eight of ten re-runs, so the per-page retry pass never ran.  The retry
window is now 900 seconds and the workflow code budget 1800 seconds
(`34f3f91`), so a later run can at least reach the page pass.

Run `47666023108` (15:17Z, manual, `keys=2`) validated that window
(`443087e`).  It scanned 13062 links into 4023 distinct workers; 49 were in
the inventory and 3841 were skipped as recently tested, leaving 133 fresh
rows.  All 133 were verified (26/37/33/37 per shard) and none survived, so
the inventory stayed at 59 rows / 52 active / 40 worker hosts while `seen`
grew from 4724 to 4853 (cap 5000).

```text
scanned       13062
unique workers 4023
skipped_known    49
skipped_seen   3841
fresh           133
selected        133
```

GitHub throttling was even worse than the previous hour: 11 of 12 queries
returned zero in the first pass; only `"vless://" "ed=2560"` returned 100
files, with pages 2-5 missing.  The second pass re-ran all eleven zero
queries for about 800 seconds and recovered 500 files from `vless pages.dev`
and 200 from `"proxyip" "workers.dev"`; the page pass finally ran in the
remaining 150 seconds but reached only three of twelve pages, so page 3 of
`"vless://" "ed=2560"` came back (100 files) while pages 4-5 and the
`"proxyip"` misses were left.  Total fetched input was 1053 files (900 code +
304 tree).  The page pass now runs first (`5ee60c6`).

The fresh pool was led by `Argh73/VpnConfigCollector` (46) — normally the
most productive source — plus `kofukuDESU/IPextract` (18),
`Supprise0901/fetchNodes` (18), `yafeisun/v2raynode` (14) and
`coldwater-10/V2ray-Config` (8).  All 46 `Argh73` rows died, so the zero run
is again candidate quality / deployment churn rather than shard failure.
This is the second consecutive zero-alive run (`47660009229`,
`47666023108`).

The `8n9qi6t-owl…workers.dev` deployment shows why the worker-host count is
the stable metric.  Its nine UUID credentials were all in the active
inventory, seven of them verified at 13:35Z, but a 14:40Z re-probe through the
same healthy key returned `000` for every one while other workers on that key
still answered.  A multi-UUID deployment can lose all of its credentials
within an hour, so the seven new UUID rows from run `47651116607` are not
seven independent finds; 40 distinct worker hosts is the honest count.

## Pipeline

1. `scripts/discover_instances.py` collects Worker/Pages VLESS links, skipping
   the inventory and candidates tested in the last 14 days.
2. `scripts/verify_instances.py` opens every candidate with real Xray in
   parallel shards; a non-`000` Google code marks it alive.
3. `scripts/merge_instances.py` persists `data/instances.json`,
   `data/validated-instances.json` and `data/seen-candidates.json` to the
   `state` branch.  If another run pushed state between the merge and the
   push, the retry re-runs the merge against the freshly fetched state, so
   both runs' rows survive.  The next CN-pool run restores the validated
   subset.
4. `scripts/build_subscription.py` + `scripts/verify_subscription.py` do the
   base64 send -> receive -> probe round-trip and demote nodes that stopped
   carrying traffic.  Because the e2e job probes for tens of minutes, its
   result is applied with `scripts/merge_inventory_status.py`: only statuses
   newer than the freshly fetched state are written, so rows discovered while
   the job ran survive.
