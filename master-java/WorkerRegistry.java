import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

final class WorkerRegistry {
    static final class WorkerInfo {
        final String id;
        int cores;
        volatile double load;
        volatile long lastHeartbeatMs;
        volatile long batchesDone;
        volatile long pagesDone;
        volatile String state = "active";

        WorkerInfo(String id) {
            this.id = id;
        }
    }

    static final class Batch {
        final long id;
        final String workerId;
        final List<String> urls;

        Batch(long id, String workerId, List<String> urls) {
            this.id = id;
            this.workerId = workerId;
            this.urls = urls;
        }
    }

    private final Map<String, WorkerInfo> workers = new ConcurrentHashMap<>();
    private final Map<Long, Batch> inFlight = new ConcurrentHashMap<>();

    void register(String id, int cores) {
        WorkerInfo info = workers.computeIfAbsent(id, WorkerInfo::new);
        info.cores = cores;
        info.state = "active";
        info.lastHeartbeatMs = System.currentTimeMillis();
    }

    void markFinished(String id) {
        WorkerInfo info = workers.get(id);
        if (info != null) info.state = "done";
    }

    void heartbeat(String id, double load) {
        WorkerInfo info = workers.get(id);
        if (info != null) {
            info.load = load;
            info.lastHeartbeatMs = System.currentTimeMillis();
        }
    }

    void assign(long batchId, String workerId, List<String> urls) {
        inFlight.put(batchId, new Batch(batchId, workerId, urls));
    }

    boolean completeBatch(long batchId, String workerId, int pages) {
        // After a master restart a stale worker can resubmit a batch id that
        // the new master handed to someone else - reject those by owner.
        Batch batch = inFlight.get(batchId);
        if (batch == null || !batch.workerId.equals(workerId)) return false;
        inFlight.remove(batchId);
        WorkerInfo info = workers.get(workerId);
        if (info != null) {
            info.batchesDone++;
            info.pagesDone += pages;
        }
        return true;
    }

    List<String> retire(String workerId) {
        List<String> requeue = new ArrayList<>();
        for (Batch batch : inFlight.values()) {
            if (batch.workerId.equals(workerId)) {
                requeue.addAll(batch.urls);
                inFlight.remove(batch.id);
            }
        }
        WorkerInfo info = workers.get(workerId);
        if (info != null) info.state = "dead";
        return requeue;
    }

    List<String> timedOut(long timeoutMs) {
        long now = System.currentTimeMillis();
        List<String> dead = new ArrayList<>();
        for (WorkerInfo info : workers.values()) {
            if ("active".equals(info.state) && now - info.lastHeartbeatMs > timeoutMs) dead.add(info.id);
        }
        return dead;
    }

    int inFlightCount() {
        return inFlight.size();
    }

    List<Batch> snapshotInflight() {
        return new ArrayList<>(inFlight.values());
    }

    List<Map<String, Object>> snapshot() {
        long now = System.currentTimeMillis();
        List<Map<String, Object>> nodes = new ArrayList<>();
        List<String> ids = new ArrayList<>(workers.keySet());
        Collections.sort(ids);
        for (String id : ids) {
            WorkerInfo info = workers.get(id);
            Map<String, Object> node = new LinkedHashMap<>();
            node.put("id", id);
            node.put("cores", info.cores);
            node.put("load", info.load);
            node.put("state", info.state);
            node.put("batches_done", info.batchesDone);
            node.put("pages_done", info.pagesDone);
            node.put("last_heartbeat_age_s", Math.max(0, (now - info.lastHeartbeatMs) / 1000.0));
            nodes.add(node);
        }
        return nodes;
    }
}
