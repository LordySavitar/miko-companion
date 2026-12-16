package com.miko.bridge;

import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.fabricmc.fabric.api.message.v1.ServerMessageEvents;
import net.fabricmc.fabric.api.networking.v1.PayloadTypeRegistry;
import net.fabricmc.fabric.api.networking.v1.ServerPlayConnectionEvents;
import net.fabricmc.fabric.api.networking.v1.ServerPlayNetworking;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public final class MikoBridgeMod implements ModInitializer {
    public static final String MOD_ID = "miko-bridge";
    private static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    @Override
    public void onInitialize() {
        MikoConfig config = MikoConfig.load();
        MikoBridgeClient client = new MikoBridgeClient(config);
        MikoGameController controller = new MikoGameController(config, client);
        client.setController(controller);

        ServerLifecycleEvents.SERVER_STARTED.register(controller::onServerStarted);
        ServerLifecycleEvents.SERVER_STOPPING.register(server -> controller.onServerStopping());
        ServerTickEvents.END_SERVER_TICK.register(controller::onServerTick);
        ServerPlayConnectionEvents.JOIN.register(
            (handler, sender, server) -> controller.onPlayerJoin(handler.player)
        );
        ServerMessageEvents.CHAT_MESSAGE.register((message, sender, params) -> {
            String content;
            try {
                content = message.signedContent();
            } catch (RuntimeException exc) {
                content = "";
            }
            controller.onChat(sender, content);
        });
        PayloadTypeRegistry.playS2C().register(MikoSayPayload.TYPE, MikoSayPayload.CODEC);
        PayloadTypeRegistry.playS2C().register(MikoStatusPayload.TYPE, MikoStatusPayload.CODEC);
        PayloadTypeRegistry.playC2S().register(MikoActionPayload.TYPE, MikoActionPayload.CODEC);
        ServerPlayNetworking.registerGlobalReceiver(MikoActionPayload.TYPE, (payload, context) -> {
            context.server().execute(() -> controller.handleClientAction(payload.action()));
        });
        LOGGER.info(
            "Miko Bridge carregado (fake player: {}, ponte {}:{})",
            config.fakePlayerName,
            config.host,
            config.port
        );
    }
}
