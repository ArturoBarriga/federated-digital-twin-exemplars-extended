
// Complex Event Processing (CEP) engine of a rice plot DT, based on Esper.
//
//  1. Receives the readings of the plot as events (POST /events)
//  2. Evaluates the expert rules of the rice cooperative, written in EPL
//     (rules.epl, one rule per disease), and records every match
//  3. Returns the rules that have matched since a given time
//     (GET /detections?since=<ISO 8601 time>), which the plot DT requests in
//     every assessment

import com.espertech.esper.common.client.EPCompiled;
import com.espertech.esper.common.client.EventBean;
import com.espertech.esper.common.client.configuration.Configuration;
import com.espertech.esper.compiler.client.CompilerArguments;
import com.espertech.esper.compiler.client.EPCompilerProvider;
import com.espertech.esper.runtime.client.EPDeployment;
import com.espertech.esper.runtime.client.EPRuntime;
import com.espertech.esper.runtime.client.EPRuntimeProvider;
import com.espertech.esper.runtime.client.EPStatement;
import com.google.gson.Gson;
import com.google.gson.reflect.TypeToken;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;

public class CepEngine {

    private static final String EVENT_TYPE = "PlotReading";
    private static final String[] MEASUREMENTS = {
        "air_temperature", "relative_humidity", "leaf_wetness", "floodwater_level"
    };
    private static final int MAX_DETECTIONS = 20000;
    private static final Gson GSON = new Gson();

    // One match of a rule
    private static class Detection {
        final String disease;
        final Instant time;

        Detection(String disease, Instant time) {
            this.disease = disease;
            this.time = time;
        }
    }

    private static final List<Detection> detections = new ArrayList<>();
    private static EPRuntime runtime;
    private static long eventsReceived = 0;

    public static void main(String[] args) throws Exception {
        int port = Integer.parseInt(env("CEP_PORT", "8000"));
        String rulesPath = env("RULES_PATH", "rules.epl");

        // Event type of the readings sent by the plot DT
        Configuration configuration = new Configuration();
        Map<String, Object> properties = new LinkedHashMap<>();
        properties.put("plot_id", String.class);
        properties.put("observed_at", String.class);
        for (String name : MEASUREMENTS) {
            properties.put(name, Double.class);
        }
        configuration.getCommon().addEventType(EVENT_TYPE, properties);

        // Compile and deploy the expert rules
        String rules = new String(Files.readAllBytes(Paths.get(rulesPath)), StandardCharsets.UTF_8);
        EPCompiled compiled = EPCompilerProvider.getCompiler().compile(rules, new CompilerArguments(configuration));
        runtime = EPRuntimeProvider.getDefaultRuntime(configuration);
        EPDeployment deployment = runtime.getDeploymentService().deploy(compiled);

        // Record a detection every time a rule matches
        for (EPStatement statement : deployment.getStatements()) {
            log("Rule deployed: " + statement.getName());
            statement.addListener((newEvents, oldEvents, stmt, rt) -> {
                if (newEvents == null) {
                    return;
                }
                for (EventBean event : newEvents) {
                    record(String.valueOf(event.get("disease")));
                }
            });
        }

        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/events", CepEngine::handleEvents);
        server.createContext("/detections", CepEngine::handleDetections);
        server.createContext("/health", CepEngine::handleHealth);
        server.setExecutor(Executors.newFixedThreadPool(2));
        server.start();
        log("Listening on port " + port);
    }

    private static void record(String disease) {
        Instant now = Instant.now();
        synchronized (detections) {
            detections.add(new Detection(disease, now));
            if (detections.size() > MAX_DETECTIONS) {
                detections.remove(0);
            }
        }
        log("RULE MATCHED: " + disease);
    }

    // POST /events: send one reading of the plot to the Esper runtime
    private static void handleEvents(HttpExchange exchange) throws IOException {
        if (!"POST".equals(exchange.getRequestMethod())) {
            send(exchange, 405, Map.of("error", "method not allowed"));
            return;
        }
        try {
            String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            Map<String, Object> reading = GSON.fromJson(body, new TypeToken<Map<String, Object>>() { }.getType());
            Map<String, Object> event = new LinkedHashMap<>();
            event.put("plot_id", String.valueOf(reading.get("plot_id")));
            event.put("observed_at", String.valueOf(reading.get("observed_at")));
            for (String name : MEASUREMENTS) {
                event.put(name, ((Number) reading.get(name)).doubleValue());
            }
            long received;
            synchronized (CepEngine.class) {
                eventsReceived++;
                received = eventsReceived;
                runtime.getEventService().sendEventMap(event, EVENT_TYPE);
            }
            log("Event " + received + " received: " + event);
            Map<String, Object> response = new LinkedHashMap<>();
            response.put("status", "ok");
            response.put("events_received", received);
            send(exchange, 200, response);
        } catch (RuntimeException e) {
            send(exchange, 400, Map.of("error", "invalid event: " + e));
        }
    }

    // GET /detections?since=<ISO 8601 time>: rules that have matched since the given time
    private static void handleDetections(HttpExchange exchange) throws IOException {
        Instant since = Instant.EPOCH;
        String query = exchange.getRequestURI().getRawQuery();
        if (query != null) {
            for (String parameter : query.split("&")) {
                String[] pair = parameter.split("=", 2);
                if (pair.length == 2 && pair[0].equals("since") && !pair[1].isEmpty()) {
                    // A '+' that was not URL-encoded is decoded as a space
                    String value = URLDecoder.decode(pair[1], StandardCharsets.UTF_8).replace(' ', '+');
                    try {
                        since = OffsetDateTime.parse(value).toInstant();
                    } catch (RuntimeException e) {
                        send(exchange, 400, Map.of("error", "invalid since: " + value));
                        return;
                    }
                }
            }
        }

        // Summarise the matches of each rule
        Map<String, Map<String, Object>> summary = new LinkedHashMap<>();
        synchronized (detections) {
            for (Detection detection : detections) {
                if (detection.time.isBefore(since)) {
                    continue;
                }
                Map<String, Object> entry = summary.get(detection.disease);
                if (entry == null) {
                    entry = new LinkedHashMap<>();
                    entry.put("disease", detection.disease);
                    entry.put("matches", 0);
                    entry.put("first_match", detection.time.toString());
                    summary.put(detection.disease, entry);
                }
                entry.put("matches", (Integer) entry.get("matches") + 1);
                entry.put("last_match", detection.time.toString());
            }
        }

        Map<String, Object> response = new LinkedHashMap<>();
        response.put("since", since.toString());
        response.put("events_received", eventsReceived);
        response.put("detections", new ArrayList<>(summary.values()));
        send(exchange, 200, response);
    }

    private static void handleHealth(HttpExchange exchange) throws IOException {
        send(exchange, 200, Map.of("status", "ok"));
    }

    private static void send(HttpExchange exchange, int code, Object body) throws IOException {
        byte[] bytes = GSON.toJson(body).getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(code, bytes.length);
        try (OutputStream output = exchange.getResponseBody()) {
            output.write(bytes);
        }
    }

    private static String env(String name, String defaultValue) {
        String value = System.getenv(name);
        return value == null || value.isEmpty() ? defaultValue : value;
    }

    private static void log(String message) {
        System.out.println("[CEP Engine][" + Instant.now() + "] " + message);
    }
}
