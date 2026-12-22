PDC SENTIMENT CLUSTER - WORKER PACKAGE
=======================================

You need NOTHING installed on this laptop (no Python, no Java, no compiler).

Setup
-----
1. Unzip this folder anywhere, for example D:\worker-package
2. Get the master IP address from the demo lead
   (it is printed in the master console, e.g. 192.168.43.10)
3. Make sure this laptop is connected to the same hotspot as the master laptop
4. Double-click run_worker.bat, or in CMD:

      run_worker.bat 192.168.43.10 w2

   argument 1 = master IP
   argument 2 = your worker id (w2, w3, ...)

5. Keep the window open during the whole demo.
   Closing the window = node failure (that is actually a planned demo feature!)

What you should see
-------------------
   [worker] connected to master <ip>:9000 as w2 (cores=N)
   [worker] batch 5 done (25 ok, 0 failed) | total 75 pages | csv updated
   ...
   [worker] all work complete, N pages analyzed | csv: results\w2_run.csv

Troubleshooting
---------------
- "cannot connect to master": wrong IP, firewall on the master laptop,
  or you are not on the same hotspot network.
- If Windows SmartScreen warns: click "More info" -> "Run anyway".
- If it complains about a missing .dll: tell the demo lead - the package
  was built without all required DLLs.
