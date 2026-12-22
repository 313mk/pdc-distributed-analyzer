# Deployment & Demo Runbook

This guide covers (A) one-time setup, (B) the local single-laptop workflow,
(C) building the friend worker package, (D) the live 2-3 laptop hotspot demo,
(E) real-URL testing, (F) troubleshooting.

## A. One-time setup on the master laptop (do this ONCE at home)

Windows Firewall blocks incoming connections by default. Open CMD **as
Administrator** and run:

```
netsh advfirewall firewall add rule name="PDC mock server" dir=in action=allow protocol=TCP localport=8000
netsh advfirewall firewall add rule name="PDC master tcp" dir=in action=allow protocol=TCP localport=9000
netsh advfirewall firewall add rule name="PDC dashboard" dir=in action=allow protocol=TCP localport=8080
```

If a Windows Firewall popup appears the first time you run the server/master,
click "Allow access" instead (it covers both private and public networks only if
you tick both).

## B. Local build & test workflow (single laptop, daily)

Everything runs on 127.0.0.1 — no hotspot needed.

Terminal 1 (or double-click `run_master.bat` from the project root, which
compiles the master and opens both windows):

```
cd /d D:\pdc-distributed-analyzer\benchmark-tools
python mock_web_server.py
```

Terminal 2 — compile master (first time only) and run it:

```
cd /d D:\pdc-distributed-analyzer
javac -encoding UTF-8 master-java\*.java
java -cp master-java MasterServer --pages 1000 --batch-size 100
```

Terminal 3 — compile worker (first time only) and run it:

```
cd /d D:\pdc-distributed-analyzer\worker-cpp
mkdir build
g++ -std=c++17 -O2 -Wall -Iinclude src\main.cpp -o build\worker.exe -lcurl -lws2_32
build\worker.exe --master 127.0.0.1:9000 --id w1 --threads 4
```

or double-click `run_worker_local.bat`.

Then open **http://localhost:8080** in a browser: live dashboard with
throughput, sentiment distribution, node table. Two workers can run locally at
once (second one with `--id w2`).

## C. Building the worker package for friends (once, at home)

Friends need zero installs — the package carries the exe, all DLLs, and the
lexicon. In the **MSYS2 UCRT64 shell** (not CMD):

```
cd /d/pdc-distributed-analyzer
g++ -std=c++17 -O2 -Wall -Iinclude src/main.cpp -o build/worker.exe -lcurl -lws2_32
bash scripts/copy_worker_dlls.sh
```

The script creates `worker-cpp/package/` containing: worker.exe, dlls/, lexicon/,
run_worker.bat, README.txt, and curl-ca-bundle.crt (for HTTPS to real sites).
Check it printed "dlls copied: N" with N >= 10. If fewer, run
`ldd build/worker.exe` and copy every listed DLL into package/dlls/ manually.

Right-click `package` -> Send to -> Compressed folder -> send that zip to your
friends (WhatsApp/USB/email).

## D. Live demo day (mobile hotspot, 2-3 laptops)

1. Master laptop: enable **mobile hotspot** (Settings -> Network -> Mobile
   hotspot), then double-click `run_master.bat`.
2. Read the master console line: `lan ip: 192.168.x.x (workers connect with
   --master 192.168.x.x:9000)`. The master picks the interface that owns the
   default route (the hotspot adapter), so this is normally the right one. If it
   also prints an "all candidate ips" line and workers still cannot connect,
   give friends the hotspot ip (`ipconfig` -> Wireless LAN adapter -> IPv4
   Address) and rerun the master with `--mock-base http://<that-ip>:8000`.
3. Friends: join the hotspot, unzip the worker package, run
   `run_worker.bat <master-ip> w2` (and w3 on the third laptop).
4. Watch the dashboard at http://localhost:8080 on the master laptop: node
   cards appear for w1/w2/w3, throughput climbs, batches distribute.
5. **Fault-tolerance demo moment**: close one worker window (or kill its CMD).
   Within ~6 seconds the master logs `worker w2 timed out: requeued N urls`
   and the dashboard shows the node dead; surviving workers finish its work.
   Pages done still reaches 1000 with failed=0 — no data lost.
6. Repeat runs: just rerun the master (workers reconnect automatically with the
   same id). Delete `results\*.csv` between runs if you want clean files.

Why a hotspot: university Wi-Fi usually has AP isolation (clients cannot see
each other). A phone/laptop hotspot is a private LAN and always works.

## E. Testing with real URLs

`data/real_urls.txt` ships with ~12 stable public pages (Wikipedia, Project
Gutenberg, python.org...). Two ways to use it:

Worker standalone (no master needed):

```
cd /d D:\pdc-distributed-analyzer\worker-cpp
build\worker.exe --urls ..\data\real_urls.txt --threads 4
```

Full cluster on real URLs (master distributes the list in batches):

```
java -cp master-java MasterServer --urls ..\data\real_urls.txt --batch-size 5
build\worker.exe --master 127.0.0.1:9000 --id w1 --rate-limit 5
```

Politeness rules (rate limiting landed in Phase 4):
- pass `--rate-limit 5` (or lower) to workers on real urls: a token bucket
  caps every worker at 5 requests/sec per host with burst 5;
- keep real lists small (10-50 urls), prefer one domain per test;
- do not hammer a single site with thousands of requests;
- the mock server remains the default for benchmarks and demos so numbers are
  reproducible and no external service can fail your demo.

For HTTPS to real sites from a friend laptop, the package already carries
`curl-ca-bundle.crt`; the worker picks it up automatically from its folder.

## F. Troubleshooting

| Symptom | Cause & fix |
|---|---|
| Worker: "cannot resolve/connect" | wrong IP; firewall rule missing (section A); laptops not on same hotspot |
| Dashboard loads but workers never appear | firewall blocks 9000 on master; re-run section A as Administrator |
| "0xc000007b" or missing .dll error on friend laptop | package missing DLLs; rebuild package (section C), check ldd output |
| HTTPS real URLs fail with certificate error | curl-ca-bundle.crt not next to worker.exe; copy it from the package build |
| Master IP changed after reconnecting hotspot | rerun master, read the new `lan ip:` line, tell friends |
| Ports busy (previous run alive) | close the old CMD windows first |
| Worker exits after "no reply to REQUEST_WORK" repeatedly | master was closed mid-run; start master again — workers retry 10 times then save their CSV |
| Antivirus deletes worker.exe | add the package folder to exclusions; false positive from unsigned exe |
