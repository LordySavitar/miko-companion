package com.miko.bridge;

import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.ResourceLocation;

public record MikoStatusPayload(String text) implements CustomPacketPayload {
    public static final CustomPacketPayload.Type<MikoStatusPayload> TYPE =
        new CustomPacketPayload.Type<>(
            ResourceLocation.fromNamespaceAndPath("miko-bridge", "status")
        );

    public static final StreamCodec<FriendlyByteBuf, MikoStatusPayload> CODEC =
        StreamCodec.of(
            (buf, payload) -> buf.writeUtf(payload.text(), 200),
            buf -> new MikoStatusPayload(buf.readUtf(200))
        );

    @Override
    public CustomPacketPayload.Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
