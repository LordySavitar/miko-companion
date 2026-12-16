package com.miko.bridge;

import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.ResourceLocation;

public record MikoActionPayload(String action) implements CustomPacketPayload {
    public static final CustomPacketPayload.Type<MikoActionPayload> TYPE =
        new CustomPacketPayload.Type<>(
            ResourceLocation.fromNamespaceAndPath("miko-bridge", "action")
        );

    public static final StreamCodec<FriendlyByteBuf, MikoActionPayload> CODEC =
        StreamCodec.of(
            (buf, payload) -> buf.writeUtf(payload.action(), 64),
            buf -> new MikoActionPayload(buf.readUtf(64))
        );

    @Override
    public CustomPacketPayload.Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
