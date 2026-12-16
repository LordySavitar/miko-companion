package com.miko.bridge.client;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import net.fabricmc.loader.api.FabricLoader;

public final class MikoClientConfig {
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

    public String skinFile = "";
    public boolean skinSlim = false;
    public boolean ttsEnabled = true;
    public double ttsVolume = 0.75;
    public boolean hudEnabled = true;

    public static Path configPath() {
        return FabricLoader.getInstance().getConfigDir().resolve("miko-client.json");
    }

    public static MikoClientConfig load() {
        Path path = configPath();
        MikoClientConfig config = new MikoClientConfig();
        try {
            if (Files.exists(path)) {
                MikoClientConfig parsed = GSON.fromJson(
                    Files.readString(path, StandardCharsets.UTF_8),
                    MikoClientConfig.class
                );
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
        if (config.skinFile == null) {
            config.skinFile = "";
        }
        config.ttsVolume = Math.max(0.0, Math.min(1.0, config.ttsVolume));
        return config;
    }

    public void save() {
        Path path = configPath();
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
}
