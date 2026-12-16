package com.miko.bridge;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import net.minecraft.server.MinecraftServer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public final class MikoBridgeClient {
    private static final Logger LOGGER = LoggerFactory.getLogger("miko-bridge");
    public static final String VERSION = "0.2.0";
    private static final Gson GSON = new Gson();

    private final MikoConfig config;
    private final HttpClient http;
    private final ConcurrentLinkedQueue<JsonObject> events = new ConcurrentLinkedQueue<>();
    private final ConcurrentLinkedQueue<JsonObject> results = new ConcurrentLinkedQueue<>();
    private volatile String stateJson = "{}";
    private volatile MinecraftServer server;
    private volatile boolean running;
    private volatile boolean registered;
    private Thread worker;
    private MikoGameController controller;
    private boolean loggedAuthError;

    public MikoBridgeClient(MikoConfig config) {
        this.config = config;
        this.http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(2))
            .build();
    }

    public void setController(MikoGameController controller) {
        this.controller = controller;
    }

    public void onServerStarted(MinecraftServer server) {
        this.server = server;
        if (config.token == null || config.token.isBlank()) {
            LOGGER.warn(
                "Token vazio: abra config/miko-bridge.json e cole o token do painel Modo Jogo da Miko."
            );
            return;
        }
        running = true;
        worker = new Thread(this::loop, "miko-gaming-bridge");
        worker.setDaemon(true);
        worker.start();
    }

    public void onServerStopping() {
        running = false;
        if (worker != null) {
            worker.interrupt();
            try {
                worker.join(1500);
            } catch (InterruptedException exc) {
                Thread.currentThread().interrupt();
            }
            worker = null;
        }
        if (registered && config.token != null && !config.token.isBlank()) {
            JsonObject body = new JsonObject();
            body.addProperty("client_id", config.clientId);
            try {
                post("/v1/unregister", body);
            } catch (IOException ignored) {
                // o servidor já pode estar encerrando
            }
        }
        registered = false;
        server = null;
    }

    public void setStateJson(String json) {
        stateJson = json == null ? "{}" : json;
    }

    public void queueEvent(JsonObject event) {
        if (event == null) {
            return;
        }
        events.offer(event);
        while (events.size() > 60) {
            events.poll();
        }
    }

    public void queueResult(String commandId, String action, boolean ok, String detail) {
        if (commandId == null || commandId.isBlank()) {
            return;
        }
        JsonObject body = new JsonObject();
        body.addProperty("client_id", config.clientId);
        body.addProperty("command_id", commandId);
        body.addProperty("ok", ok);
        body.addProperty("detail", detail == null ? "" : detail);
        results.offer(body);
        while (results.size() > 60) {
            results.poll();
        }
    }

    private void loop() {
        boolean loggedConnection = false;
        while (running) {
            try {
                if (!registered) {
                    register();
                    if (!loggedConnection) {
                        LOGGER.info(
                            "Ponte do Modo Gaming conectada em http://{}:{} (sessão {}).",
                            config.host,
                            config.port,
                            config.clientId
                        );
                        loggedConnection = true;
                    }
                }
                sendState();
                sendEvents();
                sendResults();
                pollCommands();
                Thread.sleep(config.pollIntervalMs);
            } catch (InterruptedException exc) {
                Thread.currentThread().interrupt();
                break;
            } catch (BridgeHttpException exc) {
                registered = false;
                if (exc.status == 401) {
                    if (!loggedAuthError) {
                        LOGGER.warn("A Miko recusou o token da ponte (401). Atualize config/miko-bridge.json.");
                        loggedAuthError = true;
                    }
                    sleepQuietly(2000);
                } else {
                    LOGGER.debug("Ponte respondeu HTTP {}: {}", exc.status, exc.body);
                    sleepQuietly(Math.max(500, config.pollIntervalMs));
                }
            } catch (Exception exc) {
                registered = false;
                if (loggedConnection) {
                    LOGGER.warn("Ponte do Modo Gaming indisponível: {}", exc.getMessage());
                    loggedConnection = false;
                }
                sleepQuietly(1000);
            }
        }
    }

    private void sleepQuietly(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException exc) {
            Thread.currentThread().interrupt();
        }
    }

    private void register() throws IOException {
        JsonObject body = new JsonObject();
        body.addProperty("client_id", config.clientId);
        body.addProperty("adapter", "minecraft-fabric");
        body.addProperty("version", VERSION);
        body.addProperty("game", "Minecraft Java 1.21.1");
        JsonArray actions = new JsonArray();
        addAction(actions, "say", "none", "Falar no chat do jogo como Miko.");
        addAction(actions, "follow_player", "low", "Seguir o jogador mais próximo.");
        addAction(actions, "come_here", "low", "Vir até o jogador.");
        addAction(actions, "stop", "low", "Parar de andar/atacar/usar.");
        addAction(actions, "guard_area", "low", "Guardar a área atual atacando hostis.");
        addAction(actions, "collect_nearby_items", "low", "Recolher itens soltos por perto.");
        addAction(actions, "attack_hostile", "low", "Atacar o mob hostil mais próximo.");
        addAction(actions, "use_item", "low", "Usar um item da hotbar (params.item).");
        addAction(actions, "place_block", "high", "Colocar bloco da hotbar (params.block, x/y/z opcionais).");
        addAction(actions, "break_block", "high", "Quebrar bloco à frente ou em x/y/z.");
        addAction(actions, "tend_crops", "low", "Cuidar da plantação (colher, replantar, plantar).");
        addAction(actions, "feed_animals", "low", "Alimentar animais próximos da base.");
        addAction(actions, "manage_chests", "low", "Guardar/retirar itens dos baús vinculados.");
        addAction(actions, "start_automation", "low", "Ligar a Miko cuidadora automática.");
        addAction(actions, "stop_automation", "low", "Desligar a automação da Miko.");
        body.add("actions", actions);
        JsonObject response = post("/v1/register", body);
        if (!response.has("ok") || !response.get("ok").getAsBoolean()) {
            throw new IOException("registro recusado pela Miko");
        }
        registered = true;
        loggedAuthError = false;
        LOGGER.info(
            "Registrado na Miko como {} (modo {}).",
            response.has("session_id") ? response.get("session_id").getAsString() : config.clientId,
            response.has("mode") ? response.get("mode").getAsString() : "?"
        );
    }

    private static void addAction(JsonArray actions, String id, String risk, String description) {
        JsonObject action = new JsonObject();
        action.addProperty("id", id);
        action.addProperty("risk", risk);
        action.addProperty("description", description);
        actions.add(action);
    }

    private void sendState() throws IOException {
        MinecraftServer current = server;
        if (current == null) {
            return;
        }
        String json = stateJson;
        if (json == null || json.isBlank()) {
            return;
        }
        JsonObject body = new JsonObject();
        body.addProperty("client_id", config.clientId);
        body.add("state", JsonParser.parseString(json));
        post("/v1/state", body);
    }

    private void sendEvents() throws IOException {
        List<JsonObject> batch = new ArrayList<>();
        for (int i = 0; i < 20; i++) {
            JsonObject event = events.poll();
            if (event == null) {
                break;
            }
            batch.add(event);
        }
        if (batch.isEmpty()) {
            return;
        }
        JsonObject body = new JsonObject();
        body.addProperty("client_id", config.clientId);
        JsonArray array = new JsonArray();
        for (JsonObject event : batch) {
            array.add(event);
        }
        body.add("events", array);
        try {
            post("/v1/events", body);
        } catch (IOException exc) {
            for (int i = batch.size() - 1; i >= 0; i--) {
                events.offer(batch.get(i));
            }
            throw exc;
        }
    }

    private void sendResults() throws IOException {
        while (true) {
            JsonObject body = results.poll();
            if (body == null) {
                return;
            }
            try {
                post("/v1/result", body);
            } catch (BridgeHttpException exc) {
                if (exc.status == 400) {
                    LOGGER.debug("Resultado descartado pela Miko: {}", exc.body);
                    continue;
                }
                results.offer(body);
                throw exc;
            } catch (IOException exc) {
                results.offer(body);
                throw exc;
            }
        }
    }

    private void pollCommands() throws IOException {
        String query = URLEncoder.encode(config.clientId, StandardCharsets.UTF_8);
        JsonObject response = get("/v1/commands?client_id=" + query);
        if (!response.has("commands") || !response.get("commands").isJsonArray()) {
            return;
        }
        MinecraftServer current = server;
        if (current == null || controller == null) {
            return;
        }
        for (JsonElement element : response.getAsJsonArray("commands")) {
            if (!element.isJsonObject()) {
                continue;
            }
            JsonObject command = element.getAsJsonObject();
            current.execute(() -> controller.executeCommand(command));
        }
    }

    private URI uri(String path) {
        String host = config.host == null || config.host.isBlank() ? "127.0.0.1" : config.host;
        if (host.equalsIgnoreCase("localhost")) {
            host = "127.0.0.1";
        }
        return URI.create("http://" + host + ":" + config.port + path);
    }

    private HttpRequest.Builder requestBuilder(String path) {
        return HttpRequest.newBuilder(uri(path))
            .timeout(Duration.ofSeconds(4))
            .header("Content-Type", "application/json")
            .header("Accept", "application/json")
            .header("X-Miko-Token", config.token);
    }

    private JsonObject post(String path, JsonObject body) throws IOException {
        HttpRequest request = requestBuilder(path)
            .POST(HttpRequest.BodyPublishers.ofString(GSON.toJson(body), StandardCharsets.UTF_8))
            .build();
        return send(request);
    }

    private JsonObject get(String path) throws IOException {
        HttpRequest request = requestBuilder(path).GET().build();
        return send(request);
    }

    private JsonObject send(HttpRequest request) throws IOException {
        try {
            HttpResponse<String> response = http.send(
                request,
                HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8)
            );
            int status = response.statusCode();
            if (status != 200) {
                throw new BridgeHttpException(status, response.body());
            }
            if (response.body() == null || response.body().isBlank()) {
                return new JsonObject();
            }
            JsonElement parsed = JsonParser.parseString(response.body());
            return parsed.isJsonObject() ? parsed.getAsJsonObject() : new JsonObject();
        } catch (InterruptedException exc) {
            Thread.currentThread().interrupt();
            throw new IOException("requisição interrompida", exc);
        }
    }

    private static final class BridgeHttpException extends IOException {
        final int status;
        final String body;

        BridgeHttpException(int status, String body) {
            super("HTTP " + status + ": " + (body == null ? "" : body));
            this.status = status;
            this.body = body == null ? "" : body;
        }
    }
}
