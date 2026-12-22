import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.List;

final class WorkerHandler implements Runnable {
    private final Socket socket;
    private final MasterServer master;
    private String workerId;
    private boolean notifiedDone;

    WorkerHandler(Socket socket, MasterServer master) {
        this.socket = socket;
        this.master = master;
    }

    @Override
    public void run() {
        try {
            socket.setTcpNoDelay(true);
            socket.setSoTimeout(30000);
        } catch (IOException e) {
            master.log("socket setup failed: " + e.getMessage());
            return;
        }
        try (BufferedReader in = new BufferedReader(
                new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8));
             PrintWriter out = new PrintWriter(
                new OutputStreamWriter(socket.getOutputStream(), StandardCharsets.UTF_8), true)) {
            String line;
            while ((line = in.readLine()) != null) {
                String trimmed = line.trim();
                if (trimmed.isEmpty()) continue;
                String[] tokens = trimmed.split("\\s+");
                switch (tokens[0]) {
                    case "REGISTER" -> handleRegister(tokens, out);
                    case "HEARTBEAT" -> {
                        if (workerId != null && tokens.length > 2) {
                            master.registry.heartbeat(workerId, Double.parseDouble(tokens[2]));
                        }
                    }
                    case "REQUEST_WORK" -> handleRequestWork(tokens, out);
                    case "SUBMIT_RESULT" -> handleSubmit(trimmed.split(" ", 4), out);
                    default -> master.log("unknown command '" + tokens[0] + "' from " + workerId);
                }
            }
        } catch (Exception e) {
            master.log("connection error with " + workerId + ": " + e.getMessage());
        } finally {
            if (workerId != null) {
                if (notifiedDone) master.handleFinished(workerId);
                else master.handleDisconnect(workerId);
            }
            try {
                socket.close();
            } catch (IOException ignored) {
            }
        }
    }

    private void handleRegister(String[] tokens, PrintWriter out) {
        workerId = tokens[1];
        int cores = tokens.length > 2 ? Integer.parseInt(tokens[2]) : 0;
        master.registry.register(workerId, cores);
        master.log("worker registered: " + workerId + " (cores=" + cores + ")");
        out.println("WELCOME 3");
    }

    private void handleRequestWork(String[] tokens, PrintWriter out) {
        int want = tokens.length > 2 ? Integer.parseInt(tokens[2]) : master.batchSize;
        List<String> urls = master.frontier.takeBatch(Math.min(want, master.batchSize));
        if (urls.isEmpty()) {
            if (master.workComplete()) {
                master.log("worker " + workerId + " notified: all work complete");
                out.println("DONE");
                notifiedDone = true;
            } else {
                out.println("ASSIGN " + workerId + " -1 0 []");
            }
            return;
        }
        long batchId = master.nextBatchId();
        master.registry.assign(batchId, workerId, urls);
        master.markCheckpointDirty();
        out.println("ASSIGN " + workerId + " " + batchId + " " + urls.size() + " " + jsonArray(urls));
        master.log("batch " + batchId + " (" + urls.size() + " urls) -> " + workerId
                + " | frontier remaining " + master.frontier.remaining());
    }

    private void handleSubmit(String[] parts, PrintWriter out) {
        if (workerId == null || parts.length < 4) return;
        long batchId = Long.parseLong(parts[2]);
        boolean accepted = master.handleResult(workerId, batchId, parts[3]);
        out.println("ACK " + batchId);
        if (!accepted) master.log("late result for batch " + batchId + " ignored (batch was reassigned)");
    }

    private String jsonArray(List<String> urls) {
        StringBuilder builder = new StringBuilder("[");
        for (int i = 0; i < urls.size(); i++) {
            if (i > 0) builder.append(",");
            builder.append("\"").append(MiniJson.escape(urls.get(i))).append("\"");
        }
        builder.append("]");
        return builder.toString();
    }
}
