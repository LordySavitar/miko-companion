package com.miko.bridge.client;

import com.miko.bridge.MikoActionPayload;
import com.miko.bridge.MikoConfig;
import com.miko.bridge.MikoSayPayload;
import com.miko.bridge.MikoStatusPayload;
import com.mojang.blaze3d.platform.InputConstants;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.fabricmc.fabric.api.client.rendering.v1.HudRenderCallback;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import org.lwjgl.glfw.GLFW;

public final class MikoBridgeClientMod implements ClientModInitializer {
    private static MikoClientConfig clientConfig = new MikoClientConfig();
    private static MikoConfig bridgeConfig = new MikoConfig();
    private static KeyMapping optionsKey;
    private static KeyMapping panicKey;
    private static volatile String statusText = "";

    public static MikoClientConfig clientConfig() {
        return clientConfig;
    }

    public static MikoConfig bridgeConfig() {
        return bridgeConfig;
    }

    public static void applyConfigs(MikoClientConfig newClient, MikoConfig newBridge) {
        clientConfig = newClient == null ? new MikoClientConfig() : newClient;
        bridgeConfig = newBridge == null ? new MikoConfig() : newBridge;
        MikoSkinManager.reload(clientConfig, bridgeConfig);
    }

    @Override
    public void onInitializeClient() {
        clientConfig = MikoClientConfig.load();
        bridgeConfig = MikoConfig.load();
        MikoSkinManager.skinsDir();
        MikoSkinManager.reload(clientConfig, bridgeConfig);
        optionsKey = KeyBindingHelper.registerKeyBinding(
            new KeyMapping(
                "key.miko-bridge.options",
                InputConstants.Type.KEYSYM,
                GLFW.GLFW_KEY_K,
                "category.miko-bridge"
            )
        );
        panicKey = KeyBindingHelper.registerKeyBinding(
            new KeyMapping(
                "key.miko-bridge.panic",
                InputConstants.Type.KEYSYM,
                GLFW.GLFW_KEY_F8,
                "category.miko-bridge"
            )
        );
        ClientTickEvents.END_CLIENT_TICK.register(client -> {
            while (optionsKey.consumeClick()) {
                if (client.screen == null) {
                    client.setScreen(new MikoOptionsScreen(null, "geral"));
                }
            }
            while (panicKey.consumeClick()) {
                if (ClientPlayNetworking.canSend(MikoActionPayload.TYPE)) {
                    ClientPlayNetworking.send(new MikoActionPayload("panic"));
                }
            }
        });
        ClientPlayNetworking.registerGlobalReceiver(MikoSayPayload.TYPE, (payload, context) -> {
            context.client().execute(() -> MikoVoicePlayer.enqueue(payload.text()));
        });
        ClientPlayNetworking.registerGlobalReceiver(MikoStatusPayload.TYPE, (payload, context) -> {
            context.client().execute(() -> statusText = payload.text());
        });
        HudRenderCallback.EVENT.register((graphics, tickCounter) -> {
            if (!clientConfig.hudEnabled) {
                return;
            }
            Minecraft client = Minecraft.getInstance();
            if (client.player == null || client.options.hideGui) {
                return;
            }
            String line = statusText == null || statusText.isBlank() ? "Miko" : statusText;
            if (MikoVoicePlayer.isSpeaking()) {
                line += " · falando";
            }
            graphics.drawString(client.font, line, 6, 6, 0xFFE7D8FF, true);
        });
    }
}
