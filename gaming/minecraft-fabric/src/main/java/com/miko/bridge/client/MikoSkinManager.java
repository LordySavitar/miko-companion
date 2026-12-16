package com.miko.bridge.client;

import com.miko.bridge.MikoConfig;
import com.mojang.blaze3d.platform.NativeImage;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.texture.DynamicTexture;
import net.minecraft.client.resources.PlayerSkin;
import net.minecraft.resources.ResourceLocation;

public final class MikoSkinManager {
    private static ResourceLocation texture;
    private static PlayerSkin skin;
    private static String loadedFile = "";
    private static boolean loadedSlim = false;
    private static MikoClientConfig activeClientConfig = new MikoClientConfig();
    private static MikoConfig activeBridgeConfig = new MikoConfig();

    private MikoSkinManager() {}

    public static Path skinsDir() {
        Path dir = FabricLoader.getInstance().getConfigDir().resolve("miko-skins");
        try {
            Files.createDirectories(dir);
        } catch (IOException ignored) {
            // a pasta é criada quando possível
        }
        return dir;
    }

    public static List<String> listSkins() {
        List<String> names = new ArrayList<>();
        Path dir = skinsDir();
        try (Stream<Path> stream = Files.list(dir)) {
            stream
                .filter(path -> path.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".png"))
                .sorted(Comparator.comparing(path -> path.getFileName().toString()))
                .forEach(path -> names.add(path.getFileName().toString()));
        } catch (IOException ignored) {
            // lista vazia se a pasta não puder ser lida
        }
        return names;
    }

    public static void openFolder() {
        try {
            java.awt.Desktop.getDesktop().open(skinsDir().toFile());
        } catch (Exception ignored) {
            // sem gerenciador de arquivos disponível
        }
    }

    public static void reload(MikoClientConfig clientConfig, MikoConfig bridgeConfig) {
        activeClientConfig = clientConfig;
        activeBridgeConfig = bridgeConfig;
        String wanted = clientConfig.skinFile == null ? "" : clientConfig.skinFile.trim();
        if (
            wanted.equals(loadedFile) && loadedSlim == clientConfig.skinSlim
                && (skin != null || wanted.isEmpty())
        ) {
            return;
        }
        loadedFile = wanted;
        loadedSlim = clientConfig.skinSlim;
        skin = null;
        texture = null;
        if (wanted.isEmpty()) {
            return;
        }
        Path file = skinsDir().resolve(wanted);
        if (!Files.isRegularFile(file)) {
            return;
        }
        try (InputStream input = Files.newInputStream(file)) {
            NativeImage image = NativeImage.read(input);
            if (image.getWidth() != 64 || image.getHeight() != 64) {
                image.close();
                return;
            }
            Minecraft client = Minecraft.getInstance();
            DynamicTexture dynamic = new DynamicTexture(image);
            ResourceLocation registered = client
                .getTextureManager()
                .register(
                    "miko_skin_" + Integer.toHexString(wanted.hashCode()) + "_" + System.nanoTime(),
                    dynamic
                );
            texture = registered;
            PlayerSkin.Model model = clientConfig.skinSlim
                ? PlayerSkin.Model.SLIM
                : PlayerSkin.Model.WIDE;
            skin = new PlayerSkin(registered, null, null, null, model, false);
        } catch (IOException | RuntimeException exc) {
            System.err.println("[miko-bridge] Não consegui carregar a skin " + file + ": " + exc);
        }
    }

    public static PlayerSkin skinFor(String profileName) {
        if (skin == null || profileName == null) {
            return null;
        }
        if (!profileName.equalsIgnoreCase(activeBridgeConfig.fakePlayerName)) {
            return null;
        }
        return skin;
    }

    public static boolean hasSkin() {
        return skin != null;
    }

    public static ResourceLocation texture() {
        return texture;
    }
}
