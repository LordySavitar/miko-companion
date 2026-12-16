package com.miko.bridge.client;

import com.google.gson.Gson;
import com.google.gson.JsonObject;
import com.miko.bridge.MikoConfig;
import java.io.ByteArrayInputStream;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import javax.sound.sampled.AudioFormat;
import javax.sound.sampled.AudioInputStream;
import javax.sound.sampled.AudioSystem;
import javax.sound.sampled.SourceDataLine;

public final class MikoVoicePlayer {
    private static final Gson GSON = new Gson();
    private static final int MAX_PENDING = 4;
    private static final AtomicInteger pending = new AtomicInteger();
    private static final ExecutorService executor = Executors.newSingleThreadExecutor(runnable -> {
        Thread thread = new Thread(runnable, "miko-voice");
        thread.setDaemon(true);
        return thread;
    });
    private static volatile SourceDataLine currentLine;
    private static volatile boolean speaking;

    private MikoVoicePlayer() {}

    public static void enqueue(String text) {
        if (text == null || text.isBlank() || !MikoBridgeClientMod.clientConfig().ttsEnabled) {
            return;
        }
        submit(text, false);
    }

    public static void test(String text) {
        if (text == null || text.isBlank()) {
            return;
        }
        submit(text, true);
    }

    private static void submit(String text, boolean force) {
        if (pending.get() >= MAX_PENDING) {
            return;
        }
        pending.incrementAndGet();
        executor.submit(() -> {
            try {
                speakNow(text, force);
            } finally {
                pending.decrementAndGet();
            }
        });
    }

    private static void speakNow(String text, boolean force) {
        MikoClientConfig clientConfig = MikoBridgeClientMod.clientConfig();
        if (!force && !clientConfig.ttsEnabled) {
            return;
        }
        MikoConfig bridge = MikoConfig.load();
        if (bridge.token == null || bridge.token.isBlank()) {
            return;
        }
        String host = bridge.host == null || bridge.host.isBlank() ? "127.0.0.1" : bridge.host;
        if (host.equalsIgnoreCase("localhost")) {
            host = "127.0.0.1";
        }
        try {
            JsonObject body = new JsonObject();
            body.addProperty("text", text.length() > 240 ? text.substring(0, 240) : text);
            HttpClient http = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(2))
                .build();
            HttpRequest request = HttpRequest.newBuilder(
                    URI.create("http://" + host + ":" + bridge.port + "/v1/tts")
                )
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .header("X-Miko-Token", bridge.token)
                .POST(HttpRequest.BodyPublishers.ofString(GSON.toJson(body), StandardCharsets.UTF_8))
                .build();
            HttpResponse<byte[]> response = http.send(
                request,
                HttpResponse.BodyHandlers.ofByteArray()
            );
            if (response.statusCode() != 200 || response.body() == null || response.body().length == 0) {
                return;
            }
            double volume = force ? Math.max(0.25, clientConfig.ttsVolume) : clientConfig.ttsVolume;
            playWav(response.body(), volume);
        } catch (Exception exc) {
            System.err.println("[miko-bridge] TTS no jogo indisponível: " + exc.getMessage());
        }
    }

    private static void playWav(byte[] bytes, double volume) {
        try (AudioInputStream source = AudioSystem.getAudioInputStream(new ByteArrayInputStream(bytes))) {
            AudioFormat base = source.getFormat();
            AudioFormat target = new AudioFormat(
                AudioFormat.Encoding.PCM_SIGNED,
                base.getSampleRate(),
                16,
                base.getChannels(),
                base.getChannels() * 2,
                base.getSampleRate(),
                false
            );
            AudioInputStream pcmStream = AudioSystem.getAudioInputStream(target, source);
            byte[] data = pcmStream.readAllBytes();
            double gain = Math.max(0.0, Math.min(1.0, volume));
            for (int index = 0; index + 1 < data.length; index += 2) {
                short sample = (short) ((data[index] & 0xff) | (data[index + 1] << 8));
                int scaled = (int) Math.round(sample * gain);
                scaled = Math.max(-32768, Math.min(32767, scaled));
                data[index] = (byte) (scaled & 0xff);
                data[index + 1] = (byte) ((scaled >> 8) & 0xff);
            }
            speaking = true;
            try (SourceDataLine line = AudioSystem.getSourceDataLine(target)) {
                currentLine = line;
                line.open(target);
                line.start();
                line.write(data, 0, data.length);
                line.drain();
                line.stop();
            } finally {
                currentLine = null;
                speaking = false;
            }
        } catch (Exception exc) {
            speaking = false;
            currentLine = null;
        }
    }

    public static void stop() {
        SourceDataLine line = currentLine;
        currentLine = null;
        if (line != null) {
            try {
                line.stop();
                line.flush();
                line.close();
            } catch (RuntimeException ignored) {
                // linha já fechada
            }
        }
        speaking = false;
    }

    public static boolean isSpeaking() {
        return speaking;
    }
}
