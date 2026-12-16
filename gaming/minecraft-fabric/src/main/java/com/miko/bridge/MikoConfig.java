package com.miko.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import net.fabricmc.loader.api.FabricLoader;

public final class MikoConfig {
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

    public String host = "127.0.0.1";
    public int port = 8781;
    public String token = "";
    public String clientId = "minecraft-miko";
    public String fakePlayerName = "Miko";
    public boolean autoSpawnFakePlayer = true;
    public int pollIntervalMs = 300;

    public static MikoConfig load() {
        Path path = FabricLoader.getInstance().getConfigDir().resolve("miko-bridge.json");
        MikoConfig config = new MikoConfig();
        try {
            if (Files.exists(path)) {
                MikoConfig parsed = GSON.fromJson(Files.readString(path, StandardCharsets.UTF_8), MikoConfig.class);
                if (parsed != null) {
                    config = parsed;
                }
            } else {
                Files.createDirectories(path.getParent());
                Files.writeString(
                    path,
                    GSON.toJson(config) + System.lineSeparator(),
                    StandardCharsets.UTF_8
                );
            }
        } catch (IOException | RuntimeException exc) {
            System.err.println("[miko-bridge] Não consegui ler/criar " + path + ": " + exc);
        }
        config.sanitize();
        return config;
    }

    public void save() {
        Path path = FabricLoader.getInstance().getConfigDir().resolve("miko-bridge.json");
        try {
            Files.createDirectories(path.getParent());
            Files.writeString(
                path,
                GSON.toJson(this) + System.lineSeparator(),
                StandardCharsets.UTF_8
            );
        } catch (IOException exc) {
            System.err.println("[miko-bridge] Não consegui salvar " + path + ": " + exc);
        }
    }

    public boolean reloadFromDisk() {
        Path path = FabricLoader.getInstance().getConfigDir().resolve("miko-bridge.json");
        if (!Files.exists(path)) {
            return false;
        }
        try {
            MikoConfig parsed = GSON.fromJson(
                Files.readString(path, StandardCharsets.UTF_8),
                MikoConfig.class
            );
            if (parsed == null) {
                return false;
            }
            host = parsed.host;
            port = parsed.port;
            token = parsed.token;
            clientId = parsed.clientId;
            fakePlayerName = parsed.fakePlayerName;
            autoSpawnFakePlayer = parsed.autoSpawnFakePlayer;
            pollIntervalMs = parsed.pollIntervalMs;
            sanitize();
            return true;
        } catch (IOException | RuntimeException exc) {
            System.err.println("[miko-bridge] Não consegui recarregar " + path + ": " + exc);
            return false;
        }
    }

    private void sanitize() {
        host = (host == null || host.isBlank()) ? "127.0.0.1" : host.trim();
        port = Math.max(1, Math.min(65535, port));
        token = token == null ? "" : token.trim();
        String cid = clientId == null ? "" : clientId.trim();
        if (!cid.matches("[A-Za-z0-9_.-]{1,64}") || cid.equalsIgnoreCase("fake")) {
            cid = "minecraft-miko";
        }
        clientId = cid;
        String name = fakePlayerName == null ? "" : fakePlayerName.trim();
        if (!name.matches("[A-Za-z0-9_]{1,16}")) {
            name = "Miko";
        }
        fakePlayerName = name;
        pollIntervalMs = Math.max(100, Math.min(5000, pollIntervalMs));
    }
}
