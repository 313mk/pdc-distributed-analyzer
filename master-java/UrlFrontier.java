import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;

/**
 * The master's url frontier. Since Phase 4 the "seen" set is a bloom filter
 * instead of a HashSet, so dedup memory stays bounded no matter how many urls
 * are seeded. addAll() consults the filter and drops duplicates; requeueAll()
 * bypasses it because retried urls were already marked seen when assigned.
 * All methods are synchronized (frontier state is shared by worker threads).
 */
final class UrlFrontier {
    private final Deque<String> queue = new ArrayDeque<>();
    private final BloomFilter seen;
    private long accepted = 0;
    private long dropped = 0;

    UrlFrontier(long expectedItems) {
        seen = new BloomFilter(expectedItems, 0.01);
    }

    synchronized int addAll(List<String> urls) {
        int rejected = 0;
        for (String url : urls) {
            if (seen.add(url)) {
                queue.addLast(url);
                accepted++;
            } else {
                rejected++;
                dropped++;
            }
        }
        return rejected;
    }

    synchronized void requeueAll(List<String> urls) {
        for (String url : urls) {
            queue.addFirst(url);
        }
    }

    synchronized List<String> takeBatch(int limit) {
        List<String> batch = new ArrayList<>();
        while (batch.size() < limit && !queue.isEmpty()) {
            batch.add(queue.pollFirst());
        }
        return batch;
    }

    synchronized int remaining() {
        return queue.size();
    }

    synchronized List<String> snapshotQueue() {
        return new ArrayList<>(queue);
    }

    synchronized long acceptedCount() {
        return accepted;
    }

    synchronized long droppedCount() {
        return dropped;
    }

    /** Rebuilds state after a master restart: seeds the bloom filter with
     *  every url the previous run knew (queue + in flight + completed) and
     *  refills the queue with the work that was still pending. Must be called
     *  before any worker is served. */
    synchronized void restore(List<String> knownUrls, List<String> queueUrls) {
        queue.clear();
        accepted = 0;
        dropped = 0;
        for (String url : knownUrls) {
            seen.add(url);
        }
        for (String url : queueUrls) {
            queue.addLast(url);
            accepted++;
        }
    }
}
