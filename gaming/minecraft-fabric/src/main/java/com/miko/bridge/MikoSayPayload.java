package com.miko.bridge;

import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.resources.ResourceLocation;

public record MikoSayPayload(String text) implements CustomPacketPayload {
    public static final CustomPacketPayload.Type<MikoSayPayload> TYPE =
        new CustomPacketPayload.Type<>(
            ResourceLocation.fromNamespaceAndPath("miko-bridge", "say")
        );

    public static final StreamCodec<FriendlyByteBuf, MikoSayPayload> CODEC =
        StreamCodec.of(
            (buf, payload) -> buf.writeUtf(payload.text(), 250),
            buf -> new MikoSayPayload(buf.readUtf(250))
        );

    @Override
    public CustomPacketPayload.Type<? extends CustomPacketPayload> type() {
        return TYPE;
    }
}
