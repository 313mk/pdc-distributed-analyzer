import java.io.IOException;
import java.io.OutputStream;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

public final class MasterServer {
    final UrlFrontier frontier;
    final WorkerRegistry registry = new WorkerRegistry();
    final int batchSize;
    final long heartbeatTimeoutMs;

    private static final Path CHECKPOINT_PATH = Path.of("master_state", "checkpoint.json");
    private final Set<String> completedUrls = ConcurrentHashMap.newKeySet();
    private volatile boolean checkpointDirty = false;
    private long monitorTicks = 0;

    private final int tcpPort;
    private final int httpPort;
    private final AtomicLong batchIds = new AtomicLong(1);
    private final AtomicLong pagesDone = new AtomicLong();
    private final AtomicLong wordsDone = new AtomicLong();
    private final AtomicLong failedPages = new AtomicLong();
    private final AtomicLong sentimentPositive = new AtomicLong();
    private final AtomicLong sentimentNegative = new AtomicLong();
    private final AtomicLong sentimentNeutral = new AtomicLong();
    private final long startMs = System.currentTimeMillis();
    private final ScheduledExecutorService monitor = Executors.newSingleThreadScheduledExecutor();
    private final ExecutorService logPool = Executors.newSingleThreadExecutor();
    private final ArrayDeque<Long> recentDeltas = new ArrayDeque<>();
    private volatile double recentThroughput = 0.0;
    private long lastPagesSnapshot = 0;

    MasterServer(int tcpPort, int httpPort, int batchSize, long heartbeatTimeoutMs,
                 long frontierCapacity) {
        this.tcpPort = tcpPort;
        this.httpPort = httpPort;
        this.batchSize = batchSize;
        this.heartbeatTimeoutMs = heartbeatTimeoutMs;
        this.frontier = new UrlFrontier(frontierCapacity);
    }

    long nextBatchId() {
        return batchIds.getAndIncrement();
    }

    boolean workComplete() {
        return frontier.remaining() == 0 && registry.inFlightCount() == 0;
    }

    boolean handleResult(String workerId, long batchId, String payload) {
        Object parsed;
        try {
            parsed = MiniJson.parse(payload);
        } catch (RuntimeException e) {
            log("bad JSON payload from " + workerId + ": " + e.getMessage());
            return false;
        }
        if (!(parsed instanceof Map)) return false;
        Map<?, ?> map = (Map<?, ?>) parsed;
        Object results = map.get("results");
        if (!(results instanceof List)) return false;
        for (Object item : (List<?>) results) {
            if (!(item instanceof Map)) continue;
            Map<?, ?> row = (Map<?, ?>) item;
            pagesDone.incrementAndGet();
            wordsDone.addAndGet(asLong(row.get("words")));
            String label = String.valueOf(row.get("label"));
            switch (label) {
                case "positive" -> sentimentPositive.incrementAndGet();
                case "negative" -> sentimentNegative.incrementAndGet();
                default -> sentimentNeutral.incrementAndGet();
            }
        }
        Object failed = map.get("failed");
        if (failed instanceof List) failedPages.addAndGet(((List<?>) failed).size());
        boolean accepted = registry.completeBatch(batchId, workerId, ((List<?>) results).size());
        if (accepted) {
            for (Object item : (List<?>) results) {
                if (item instanceof Map) {
                    Object url = ((Map<?, ?>) item).get("url");
                    if (url != null) completedUrls.add(String.valueOf(url));
                }
            }
            if (failed instanceof List) {
                for (Object url : (List<?>) failed) completedUrls.add(String.valueOf(url));
            }
            checkpointDirty = true;
        }
        return accepted;
    }

    void handleDisconnect(String workerId) {
        List<String> requeued = registry.retire(workerId);
        checkpointDirty = true;
        if (!requeued.isEmpty()) {
            frontier.requeueAll(requeued);
            log("worker " + workerId + " disconnected: requeued " + requeued.size() + " urls");
        } else {
            log("worker " + workerId + " disconnected");
        }
    }

    void handleFinished(String workerId) {
        registry.markFinished(workerId);
        log("worker " + workerId + " finished cleanly");
    }

    void startMonitor() {
        monitor.scheduleAtFixedRate(() -> {
            monitorTicks++;
            for (String id : registry.timedOut(heartbeatTimeoutMs)) {
                List<String> requeued = registry.retire(id);
                frontier.requeueAll(requeued);
                checkpointDirty = true;
                log("worker " + id + " timed out: requeued " + requeued.size() + " urls");
            }
            long snapshot = pagesDone.get();
            long delta = snapshot - lastPagesSnapshot;
            lastPagesSnapshot = snapshot;
            recentDeltas.addLast(delta);
            if (recentDeltas.size() > 10) recentDeltas.removeFirst();
            double sum = 0;
            for (long d : recentDeltas) sum += d;
            recentThroughput = sum / (double) recentDeltas.size();
            if (monitorTicks % 5 == 0 && checkpointDirty) saveCheckpoint();
        }, 1, 1, TimeUnit.SECONDS);
    }

    void startHttp() throws IOException {
        HttpServer server = HttpServer.create(new InetSocketAddress("0.0.0.0", httpPort), 0);
        server.createContext("/", this::handleDashboard);
        server.createContext("/api/state", this::handleState);
        server.setExecutor(Executors.newFixedThreadPool(4));
        server.start();
        log("dashboard running: http://localhost:" + httpPort);
    }

    private void handleDashboard(HttpExchange exchange) throws IOException {
        byte[] body = DashboardPage.html().getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "text/html; charset=utf-8");
        exchange.sendResponseHeaders(200, body.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(body);
        }
    }

    private void handleState(HttpExchange exchange) throws IOException {
        byte[] body = stateJson().getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(200, body.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(body);
        }
    }

    String stateJson() {
        long elapsedS = Math.max(1, (System.currentTimeMillis() - startMs) / 1000);
        double throughput = recentThroughput;
        StringBuilder b = new StringBuilder();
        b.append("{");
        b.append("\"uptime_s\":").append(elapsedS).append(",");
        b.append("\"throughput\":").append(String.format(Locale.ROOT, "%.2f", throughput)).append(",");
        b.append("\"totals\":{\"pages\":").append(pagesDone.get())
            .append(",\"words\":").append(wordsDone.get())
            .append(",\"failed\":").append(failedPages.get()).append("},");
        b.append("\"sentiment\":{\"positive\":").append(sentimentPositive.get())
            .append(",\"negative\":").append(sentimentNegative.get())
            .append(",\"neutral\":").append(sentimentNeutral.get()).append("},");
        b.append("\"frontier_remaining\":").append(frontier.remaining()).append(",");
        b.append("\"completed_urls\":").append(completedUrls.size()).append(",");
        b.append("\"bloom_dropped\":").append(frontier.droppedCount()).append(",");
        b.append("\"batches_in_flight\":").append(registry.inFlightCount()).append(",");
        b.append("\"nodes\":").append(nodesJson());
        b.append("}");
        return b.toString();
    }

    private String nodesJson() {
        StringBuilder b = new StringBuilder("[");
        boolean first = true;
        for (Map<String, Object> node : registry.snapshot()) {
            if (!first) b.append(",");
            first = false;
            b.append("{");
            boolean firstField = true;
            for (Map.Entry<String, Object> entry : node.entrySet()) {
                if (!firstField) b.append(",");
                firstField = false;
                b.append("\"").append(entry.getKey()).append("\":");
                Object value = entry.getValue();
                if (value instanceof Double d) b.append(String.format(Locale.ROOT, "%.2f", d));
                else if (value instanceof String s) b.append("\"").append(s).append("\"");
                else b.append(value);
            }
            b.append("}");
        }
        b.append("]");
        return b.toString();
    }

    private static long asLong(Object value) {
        if (value instanceof Number number) return number.longValue();
        try {
            return Long.parseLong(String.valueOf(value));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    void markCheckpointDirty() {
        checkpointDirty = true;
    }

    /** Re-applies saved aggregate counters so the dashboard continues where
     *  the crashed master left off (values may be up to 5 s stale). */
    @SuppressWarnings("unchecked")
    void restoreTotals(Map<String, Object> totals) {
        pagesDone.set(asLong(totals.get("pages")));
        wordsDone.set(asLong(totals.get("words")));
        failedPages.set(asLong(totals.get("failed")));
        sentimentPositive.set(asLong(((Map<String, Object>) totals).get("positive")));
        sentimentNegative.set(asLong(((Map<String, Object>) totals).get("negative")));
        sentimentNeutral.set(asLong(((Map<String, Object>) totals).get("neutral")));
        log("aggregate counters restored: pages=" + pagesDone.get() + ", words=" + wordsDone.get());
    }

    /** Periodic frontier snapshot: queue + in-flight batches + completed urls,
     *  written atomically (tmp file + move) so a kill -9 leaves the last good
     *  file intact. At most 5 seconds of progress is lost. */
    private synchronized void saveCheckpoint() {
        try {
            StringBuilder b = new StringBuilder(4096);
            b.append("{\"saved_at\":").append(System.currentTimeMillis());
            b.append(",\"queue\":[");
            List<String> queue = frontier.snapshotQueue();
            for (int i = 0; i < queue.size(); i++) {
                if (i > 0) b.append(",");
                b.append("\"").append(MiniJson.escape(queue.get(i))).append("\"");
            }
            b.append("],\"inflight\":[");
            List<WorkerRegistry.Batch> inflight = registry.snapshotInflight();
            for (int i = 0; i < inflight.size(); i++) {
                WorkerRegistry.Batch batch = inflight.get(i);
                if (i > 0) b.append(",");
                b.append("{\"batch_id\":").append(batch.id)
                        .append(",\"worker\":\"").append(MiniJson.escape(batch.workerId))
                        .append("\",\"urls\":[");
                for (int j = 0; j < batch.urls.size(); j++) {
                    if (j > 0) b.append(",");
                    b.append("\"").append(MiniJson.escape(batch.urls.get(j))).append("\"");
                }
                b.append("]}");
            }
            b.append("],\"completed\":[");
            int i = 0;
            for (String url : completedUrls) {
                if (i > 0) b.append(",");
                b.append("\"").append(MiniJson.escape(url)).append("\"");
                i++;
            }
            b.append("],\"totals\":{\"pages\":").append(pagesDone.get())
                    .append(",\"words\":").append(wordsDone.get())
                    .append(",\"failed\":").append(failedPages.get())
                    .append(",\"positive\":").append(sentimentPositive.get())
                    .append(",\"negative\":").append(sentimentNegative.get())
                    .append(",\"neutral\":").append(sentimentNeutral.get())
                    .append("}}");
            Files.createDirectories(CHECKPOINT_PATH.getParent());
            Path tmp = CHECKPOINT_PATH.resolveSibling(CHECKPOINT_PATH.getFileName() + ".tmp");
            Files.writeString(tmp, b.toString(), StandardCharsets.UTF_8);
            try {
                Files.move(tmp, CHECKPOINT_PATH, StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.ATOMIC_MOVE);
            } catch (IOException atomicUnsupported) {
                Files.move(tmp, CHECKPOINT_PATH, StandardCopyOption.REPLACE_EXISTING);
            }
            checkpointDirty = false;
        } catch (IOException e) {
            log("checkpoint write failed: " + e.getMessage());
        }
    }

    /** Loads the checkpoint written by a previous master, or null. */
    @SuppressWarnings("unchecked")
    static Map<String, Object> loadCheckpoint() {
        if (!Files.exists(CHECKPOINT_PATH)) return null;
        try {
            Object parsed = MiniJson.parse(Files.readString(CHECKPOINT_PATH, StandardCharsets.UTF_8));
            if (parsed instanceof Map) return (Map<String, Object>) parsed;
        } catch (IOException | RuntimeException e) {
            System.out.println("[master] checkpoint unreadable, starting fresh: " + e.getMessage());
        }
        return null;
    }

    private static List<?> asList(Object value) {
        return (value instanceof List) ? (List<?>) value : List.of();
    }

    void log(String message) {
        String time = java.time.LocalTime.now().withNano(0).toString();
        logPool.execute(() -> System.out.println("[master " + time + "] " + message));
    }

    static String detectLanIp() {
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.connect(InetAddress.getByName("8.8.8.8"), 80);
            InetAddress address = socket.getLocalAddress();
            if (address.getAddress().length == 4 && !address.isLoopbackAddress()
                    && !address.isAnyLocalAddress()) {
                return address.getHostAddress();
            }
        } catch (IOException ignored) {
        }
        List<String> candidates = allLanIps();
        return candidates.isEmpty() ? "127.0.0.1" : candidates.get(0);
    }

    static List<String> allLanIps() {
        List<String> ips = new ArrayList<>();
        try {
            for (NetworkInterface nif : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!nif.isUp() || nif.isLoopback() || nif.isVirtual()) continue;
                for (InetAddress address : Collections.list(nif.getInetAddresses())) {
                    if (address.isSiteLocalAddress() && address.getAddress().length == 4
                            && !ips.contains(address.getHostAddress())) {
                        ips.add(address.getHostAddress());
                    }
                }
            }
        } catch (SocketException ignored) {
        }
        return ips;
    }

    public static void main(String[] args) throws Exception {
        int tcpPort = 9000;
        int httpPort = 8080;
        int pages = 1000;
        int batchSize = 100;
        long heartbeatTimeoutMs = 6000;
        String urlsFile = null;
        String mockBase = null;
        boolean fresh = false;
        for (int i = 0; i < args.length; i++) {
            if (args[i].equals("--fresh")) {
                fresh = true;
                continue;
            }
            if (i + 1 >= args.length) {
                printUsage();
                return;
            }
            String value = args[++i];
            switch (args[i - 1]) {
                case "--port" -> tcpPort = Integer.parseInt(value);
                case "--http-port" -> httpPort = Integer.parseInt(value);
                case "--pages" -> pages = Integer.parseInt(value);
                case "--batch-size" -> batchSize = Integer.parseInt(value);
                case "--heartbeat-timeout" -> heartbeatTimeoutMs = Long.parseLong(value);
                case "--urls" -> urlsFile = value;
                case "--mock-base" -> mockBase = value;
                default -> {
                    printUsage();
                    return;
                }
            }
        }

        Map<String, Object> checkpoint = fresh ? null : loadCheckpoint();
        List<String> seedUrls = new ArrayList<>();
        long frontierCapacity;
        if (checkpoint != null) {
            long known = asList(checkpoint.get("completed")).size()
                    + asList(checkpoint.get("queue")).size();
            for (Object batchObj : asList(checkpoint.get("inflight"))) {
                if (batchObj instanceof Map<?, ?> batch && batch.get("urls") instanceof List<?> batchUrls) {
                    known += batchUrls.size();
                }
            }
            frontierCapacity = Math.max(1, known);
        } else if (urlsFile != null) {
            seedUrls = Files.readAllLines(Path.of(urlsFile), StandardCharsets.UTF_8)
                    .stream()
                    .map(String::trim)
                    .filter(line -> !line.isEmpty() && !line.startsWith("#"))
                    .toList();
            frontierCapacity = Math.max(1, seedUrls.size());
        } else {
            frontierCapacity = Math.max(1, pages);
        }

        MasterServer master = new MasterServer(tcpPort, httpPort, batchSize, heartbeatTimeoutMs,
                frontierCapacity);
        String lanIp = detectLanIp();
        if (checkpoint != null) {
            List<String> knownUrls = new ArrayList<>();
            List<String> queueUrls = new ArrayList<>();
            for (Object url : asList(checkpoint.get("completed"))) knownUrls.add(String.valueOf(url));
            for (Object url : asList(checkpoint.get("queue"))) {
                knownUrls.add(String.valueOf(url));
                queueUrls.add(String.valueOf(url));
            }
            long requeuedInflight = 0;
            for (Object batchObj : asList(checkpoint.get("inflight"))) {
                if (batchObj instanceof Map<?, ?> batch && batch.get("urls") instanceof List<?> batchUrls) {
                    for (Object url : batchUrls) {
                        knownUrls.add(String.valueOf(url));
                        queueUrls.add(String.valueOf(url));
                        requeuedInflight++;
                    }
                }
            }
            master.frontier.restore(knownUrls, queueUrls);
            for (Object url : asList(checkpoint.get("completed"))) {
                master.completedUrls.add(String.valueOf(url));
            }
            if (checkpoint.get("totals") instanceof Map<?, ?> savedTotals) {
                @SuppressWarnings("unchecked")
                Map<String, Object> totals = (Map<String, Object>) savedTotals;
                master.restoreTotals(totals);
            }
            master.log("restored checkpoint: " + master.completedUrls.size() + " completed, "
                    + master.frontier.remaining() + " urls queued, " + requeuedInflight
                    + " in-flight urls requeued");
            master.log("delete " + CHECKPOINT_PATH + " (or pass --fresh) to start a clean run");
        } else if (urlsFile != null) {
            master.frontier.addAll(seedUrls);
            master.log("frontier seeded with " + master.frontier.acceptedCount() + " urls from " + urlsFile
                    + " | bloom dropped " + master.frontier.droppedCount() + " duplicates");
        } else {
            String base = (mockBase != null) ? mockBase : "http://" + lanIp + ":8000";
            for (int i = 0; i < pages; i++) seedUrls.add(base + "/page/" + i);
            master.frontier.addAll(seedUrls);
            master.log("frontier seeded with " + master.frontier.acceptedCount() + " mock urls from " + base
                    + " | bloom dropped " + master.frontier.droppedCount() + " duplicates");
        }
        master.log("lan ip: " + lanIp + " (workers connect with --master " + lanIp + ":" + tcpPort + ")");
        List<String> candidates = allLanIps();
        if (candidates.size() > 1) {
            master.log("all candidate ips: " + String.join(", ", candidates));
            master.log("if workers cannot connect, give friends the hotspot/wifi ip and rerun master with --mock-base http://<that-ip>:8000");
        }
        master.startMonitor();
        master.startHttp();

        try (ServerSocket serverSocket = new ServerSocket(tcpPort, 64, InetAddress.getByName("0.0.0.0"))) {
            master.log("listening for workers on 0.0.0.0:" + tcpPort);
            while (true) {
                Socket socket = serverSocket.accept();
                new Thread(new WorkerHandler(socket, master),
                        "worker-" + socket.getRemoteSocketAddress()).start();
            }
        }
    }

    private static void printUsage() {
        System.out.println("usage: java MasterServer [--port 9000] [--http-port 8080] [--pages N] "
                + "[--batch-size N] [--urls FILE] [--mock-base URL] [--heartbeat-timeout MS] [--fresh]");
    }
}
