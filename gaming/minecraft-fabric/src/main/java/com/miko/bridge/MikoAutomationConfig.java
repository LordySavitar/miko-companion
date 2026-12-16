package com.miko.bridge;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;

public final class MikoAutomationConfig {
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();

    public boolean enabled = false;
    public boolean tendCrops = true;
    public boolean feedAnimals = true;
    public boolean manageChests = true;
    public boolean sleepWhenPlayerSleeps = true;
    public boolean selfCare = true;
    public boolean autoDefend = true;
    public double radius = 24.0;
    public int baseX = Integer.MIN_VALUE;
    public int baseY = Integer.MIN_VALUE;
    public int baseZ = Integer.MIN_VALUE;
    public String baseDimension = "";
    public List<ChestLink> chests = new ArrayList<>();

    public static final class ChestLink {
        public int x;
        public int y;
        public int z;
        public String dimension = "";
        public String mode = "deposit";
    }

    public static Path configPath() {
        return FabricLoader.getInstance().getConfigDir().resolve("miko-automation.json");
    }

    public static MikoAutomationConfig load() {
        Path path = configPath();
        MikoAutomationConfig config = new MikoAutomationConfig();
        try {
            if (Files.exists(path)) {
                MikoAutomationConfig parsed = GSON.fromJson(
                    Files.readString(path, StandardCharsets.UTF_8),
                    MikoAutomationConfig.class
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
        config.sanitize();
        return config;
    }

    private void sanitize() {
        radius = Math.max(4.0, Math.min(48.0, radius));
        if (baseDimension == null) {
            baseDimension = "";
        }
        if (chests == null) {
            chests = new ArrayList<>();
        }
        chests.removeIf(link -> link == null || !(link.mode.equals("deposit") || link.mode.equals("source")));
        while (chests.size() > 24) {
            chests.remove(chests.size() - 1);
        }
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

    public boolean hasBase() {
        return baseX != Integer.MIN_VALUE && baseY != Integer.MIN_VALUE && baseZ != Integer.MIN_VALUE;
    }

    public void setBase(ServerLevel level, BlockPos pos) {
        baseX = pos.getX();
        baseY = pos.getY();
        baseZ = pos.getZ();
        baseDimension = level.dimension().location().toString();
    }

    public void clearBase() {
        baseX = Integer.MIN_VALUE;
        baseY = Integer.MIN_VALUE;
        baseZ = Integer.MIN_VALUE;
        baseDimension = "";
    }

    public boolean addChestAt(String dim, BlockPos pos, String mode) {
        if (dim == null || dim.isBlank() || !(mode.equals("deposit") || mode.equals("source"))) {
            return false;
        }
        for (ChestLink link : chests) {
            if (
                link.x == pos.getX() && link.y == pos.getY() && link.z == pos.getZ()
                    && link.dimension.equals(dim) && link.mode.equals(mode)
            ) {
                return false;
            }
        }
        if (chests.size() >= 24) {
            return false;
        }
        ChestLink link = new ChestLink();
        link.x = pos.getX();
        link.y = pos.getY();
        link.z = pos.getZ();
        link.dimension = dim;
        link.mode = mode;
        chests.add(link);
        return true;
    }

    public boolean addChest(ServerLevel level, BlockPos pos, String mode) {
        String dim = level.dimension().location().toString();
        for (ChestLink link : chests) {
            if (
                link.x == pos.getX() && link.y == pos.getY() && link.z == pos.getZ()
                    && link.dimension.equals(dim) && link.mode.equals(mode)
            ) {
                return false;
            }
        }
        if (chests.size() >= 24) {
            return false;
        }
        ChestLink link = new ChestLink();
        link.x = pos.getX();
        link.y = pos.getY();
        link.z = pos.getZ();
        link.dimension = dim;
        link.mode = mode;
        chests.add(link);
        return true;
    }

    public void clearChests() {
        chests.clear();
    }

    public List<ChestLink> chestsIn(String dimension) {
        List<ChestLink> result = new ArrayList<>();
        for (ChestLink link : chests) {
            if (link.dimension.equals(dimension)) {
                result.add(link);
            }
        }
        return result;
    }
}
