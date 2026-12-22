import java.util.BitSet;

/**
 * Space-efficient probabilistic set-membership filter used by the frontier to
 * keep url deduplication memory bounded (a HashSet of 10M urls would cost
 * ~1 GB; a 1%-FPP bloom filter for 10M urls costs ~11 MB).
 *
 * Sizing follows the standard formulas: m = -n*ln(p)/(ln2^2) bits and
 * k = (m/n)*ln2 hash functions. m is rounded up to a power of two so index
 * computation is a mask instead of a modulo. Hashing is double hashing
 * (h1 + i*h2) over two 64-bit FNV-1a variants, so k "hashes" cost only two
 * passes over the string.
 *
 * Guarantee: false negatives are impossible (a url added is never reported
 * unseen); false positives are possible at rate ~fpp (an unseen url is
 * reported as seen and simply skipped - harmless for a crawler frontier).
 * This filter is NOT thread-safe; callers (UrlFrontier) synchronize.
 */
final class BloomFilter {
    private final BitSet bits;
    private final int bitMask;      // m - 1, m is a power of two
    private final int hashCount;
    private final int bitCount;
    private final long expectedItems;
    private final double fpp;

    BloomFilter(long expectedItems, double fpp) {
        long n = Math.max(1, expectedItems);
        double ln2 = Math.log(2);
        long m = (long) Math.ceil(-n * Math.log(fpp) / (ln2 * ln2));
        int size = 1;
        while (size < m && size < (1 << 30)) size <<= 1;
        bitMask = size - 1;
        hashCount = Math.max(1, (int) Math.round((double) size / n * ln2));
        bitCount = size;
        this.expectedItems = n;
        this.fpp = fpp;
        bits = new BitSet(size);
    }

    /** Adds the item; returns true if it was probably new, false if it was
     *  probably already present. False positives do not corrupt the filter. */
    boolean add(String item) {
        long h1 = fnv1a64(item, 0xcbf29ce484222325L);
        long h2 = Long.reverse(fnv1a64(item, 0x9e3779b97f4a7c15L));
        boolean wasNew = false;
        for (int i = 0; i < hashCount; i++) {
            int index = (int) ((h1 + (long) i * h2) & bitMask);
            if (!bits.get(index)) {
                bits.set(index);
                wasNew = true;
            }
        }
        return wasNew;
    }

    long expectedItemCapacity() {
        return expectedItems;
    }

    double designFpp() {
        return fpp;
    }

    long setBits() {
        return bits.stream().count();
    }

    private static long fnv1a64(String text, long basis) {
        long hash = basis;
        for (int i = 0; i < text.length(); i++) {
            hash ^= (text.charAt(i) & 0xffL);
            hash *= 0x100000001b3L;
        }
        return hash;
    }
}
