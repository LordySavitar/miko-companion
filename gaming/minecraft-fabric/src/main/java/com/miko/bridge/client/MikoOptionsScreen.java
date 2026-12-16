package com.miko.bridge.client;

import com.miko.bridge.MikoActionPayload;
import com.miko.bridge.MikoAutomationConfig;
import com.miko.bridge.MikoConfig;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import net.fabricmc.fabric.api.client.networking.v1.ClientPlayNetworking;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.world.level.block.BarrelBlock;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;

public final class MikoOptionsScreen extends Screen {
    private static final String[] TABS = {"geral", "aparencia", "voz", "automacao", "baus"};
    private static final String[] TAB_LABELS = {"Geral", "Aparencia", "Voz", "Automacao", "Baus"};

    private final Screen parent;
    private final String tab;
    private final MikoConfig bridge;
    private final MikoClientConfig clientCfg;
    private final MikoAutomationConfig autoCfg;

    private EditBox hostBox;
    private EditBox portBox;
    private EditBox tokenBox;
    private EditBox clientIdBox;
    private EditBox fakeNameBox;
    private Button autoSpawnButton;

    private List<String> skins = new ArrayList<>();
    private int skinIndex = 0;
    private Button skinButton;
    private Button modelButton;

    private Button ttsToggle;
    private Button volumeButton;

    private Button masterButton;
    private Button cropsButton;
    private Button animalsButton;
    private Button chestsButton;
    private Button sleepButton;
    private Button selfCareButton;
    private Button defendButton;
    private Button radiusButton;
    private String message = "";

    private int contentX() {
        return Math.max(20, this.width / 2 - 130);
    }

    public MikoOptionsScreen(Screen parent, String tab) {
        super(Component.literal("Miko - Opcoes"));
        this.parent = parent;
        this.tab = tab == null || tab.isBlank() ? "geral" : tab;
        this.bridge = MikoConfig.load();
        this.clientCfg = MikoClientConfig.load();
        this.autoCfg = MikoAutomationConfig.load();
    }

    private Button button(String label, int x, int y, int width, int height, Button.OnPress press) {
        return Button.builder(Component.literal(label), press)
            .bounds(x, y, width, height)
            .build();
    }

    private static String onOff(boolean value) {
        return value ? "ON" : "OFF";
    }

    @Override
    protected void init() {
        int tabWidth = Math.max(58, Math.min(96, (Math.min(460, this.width - 20) - 16) / TABS.length));
        int total = tabWidth * TABS.length + 4 * (TABS.length - 1);
        int tabX = (this.width - total) / 2;
        for (int index = 0; index < TABS.length; index++) {
            String id = TABS[index];
            String label = (id.equals(tab) ? "* " : "") + TAB_LABELS[index];
            addRenderableWidget(
                button(label, tabX + index * (tabWidth + 4), 26, tabWidth, 18, b -> switchTab(id))
            );
        }
        int cx = this.width / 2;
        int x = contentX();
        int w = 260;
        int totalHeight = this.height;
        addRenderableWidget(
            button("Salvar", cx - 132, totalHeight - 52, 128, 20, b -> saveAll(true))
        );
        addRenderableWidget(
            button("Fechar", cx + 4, totalHeight - 52, 128, 20, b -> onClose())
        );

        if (tab.equals("geral")) {
            hostBox = new EditBox(this.font, x, 74, w, 18, Component.literal("Host"));
            hostBox.setMaxLength(80);
            hostBox.setValue(bridge.host);
            addRenderableWidget(hostBox);
            portBox = new EditBox(this.font, x, 110, w, 18, Component.literal("Porta"));
            portBox.setMaxLength(5);
            portBox.setValue(String.valueOf(bridge.port));
            addRenderableWidget(portBox);
            tokenBox = new EditBox(this.font, x, 146, w, 18, Component.literal("Token"));
            tokenBox.setMaxLength(160);
            tokenBox.setValue(bridge.token);
            addRenderableWidget(tokenBox);
            clientIdBox = new EditBox(this.font, x, 182, w, 18, Component.literal("Client ID"));
            clientIdBox.setMaxLength(64);
            clientIdBox.setValue(bridge.clientId);
            addRenderableWidget(clientIdBox);
            fakeNameBox = new EditBox(this.font, x, 218, w, 18, Component.literal("Nome do fake"));
            fakeNameBox.setMaxLength(16);
            fakeNameBox.setValue(bridge.fakePlayerName);
            addRenderableWidget(fakeNameBox);
            autoSpawnButton = button(
                "Spawn automatico do fake: " + onOff(bridge.autoSpawnFakePlayer),
                x,
                246,
                w,
                20,
                b -> {
                    bridge.autoSpawnFakePlayer = !bridge.autoSpawnFakePlayer;
                    b.setMessage(
                        Component.literal(
                            "Spawn automatico do fake: " + onOff(bridge.autoSpawnFakePlayer)
                        )
                    );
                }
            );
            addRenderableWidget(autoSpawnButton);
        } else if (tab.equals("aparencia")) {
            skins = new ArrayList<>();
            skins.add("");
            skins.addAll(MikoSkinManager.listSkins());
            skinIndex = Math.max(0, skins.indexOf(clientCfg.skinFile == null ? "" : clientCfg.skinFile));
            skinButton = button("Skin: " + skinLabel(skins.get(skinIndex)), x, 80, w, 20, b -> {
                skinIndex = (skinIndex + 1) % skins.size();
                b.setMessage(Component.literal("Skin: " + skinLabel(skins.get(skinIndex))));
            });
            addRenderableWidget(skinButton);
            modelButton = button(
                "Modelo: " + (clientCfg.skinSlim ? "Slim" : "Classico"),
                x,
                108,
                w,
                20,
                b -> {
                    clientCfg.skinSlim = !clientCfg.skinSlim;
                    b.setMessage(
                        Component.literal("Modelo: " + (clientCfg.skinSlim ? "Slim" : "Classico"))
                    );
                }
            );
            addRenderableWidget(modelButton);
            addRenderableWidget(
                button("Abrir pasta de skins", x, 136, w, 20, b -> MikoSkinManager.openFolder())
            );
            addRenderableWidget(
                button("Recarregar lista de skins", x, 164, w, 20, b -> {
                    skins = new ArrayList<>();
                    skins.add("");
                    skins.addAll(MikoSkinManager.listSkins());
                    skinIndex = Math.max(
                        0,
                        skins.indexOf(clientCfg.skinFile == null ? "" : clientCfg.skinFile)
                    );
                    if (skinButton != null) {
                        skinButton.setMessage(
                            Component.literal("Skin: " + skinLabel(skins.get(skinIndex)))
                        );
                    }
                    message = "Skins encontradas: " + (skins.size() - 1);
                })
            );
        } else if (tab.equals("voz")) {
            ttsToggle = button(
                "Voz da Miko no jogo: " + onOff(clientCfg.ttsEnabled),
                x,
                82,
                w,
                20,
                b -> {
                    clientCfg.ttsEnabled = !clientCfg.ttsEnabled;
                    b.setMessage(
                        Component.literal("Voz da Miko no jogo: " + onOff(clientCfg.ttsEnabled))
                    );
                }
            );
            addRenderableWidget(ttsToggle);
            volumeButton = button(
                "Volume: " + Math.round(clientCfg.ttsVolume * 100) + "%",
                x,
                110,
                w,
                20,
                b -> {
                    int next = (int) Math.round(clientCfg.ttsVolume * 100);
                    next = (next + 25) % 125;
                    if (next > 100) {
                        next = 0;
                    }
                    clientCfg.ttsVolume = next / 100.0;
                    b.setMessage(
                        Component.literal("Volume: " + Math.round(clientCfg.ttsVolume * 100) + "%")
                    );
                }
            );
            addRenderableWidget(volumeButton);
            addRenderableWidget(
                button("Testar voz", x, 144, 126, 20, b -> MikoVoicePlayer.test("Oi! Eu sou a Miko."))
            );
            addRenderableWidget(
                button("Parar voz", x + 134, 144, 126, 20, b -> MikoVoicePlayer.stop())
            );
        } else if (tab.equals("automacao")) {
            masterButton = button(
                "Miko cuidadora: " + onOff(autoCfg.enabled),
                x,
                64,
                w,
                20,
                b -> {
                    autoCfg.enabled = !autoCfg.enabled;
                    b.setMessage(Component.literal("Miko cuidadora: " + onOff(autoCfg.enabled)));
                }
            );
            addRenderableWidget(masterButton);
            cropsButton = taskToggle("Culturas", x, 94, autoCfg.tendCrops, value -> autoCfg.tendCrops = value);
            animalsButton = taskToggle("Animais", x + 134, 94, autoCfg.feedAnimals, value -> autoCfg.feedAnimals = value);
            chestsButton = taskToggle("Baus", x, 118, autoCfg.manageChests, value -> autoCfg.manageChests = value);
            sleepButton = taskToggle("Dormir com voce", x + 134, 118, autoCfg.sleepWhenPlayerSleeps, value -> autoCfg.sleepWhenPlayerSleeps = value);
            selfCareButton = taskToggle("Auto-cuidado", x, 142, autoCfg.selfCare, value -> autoCfg.selfCare = value);
            defendButton = taskToggle("Defender base", x + 134, 142, autoCfg.autoDefend, value -> autoCfg.autoDefend = value);
            addRenderableWidget(cropsButton);
            addRenderableWidget(animalsButton);
            addRenderableWidget(chestsButton);
            addRenderableWidget(sleepButton);
            addRenderableWidget(selfCareButton);
            addRenderableWidget(defendButton);
            addRenderableWidget(
                button("Definir base aqui", x, 172, 126, 20, b -> setBaseHere())
            );
            addRenderableWidget(
                button("Limpar base", x + 134, 172, 126, 20, b -> {
                    autoCfg.clearBase();
                    message = "Base limpa (usa a posicao da Miko).";
                })
            );
            addRenderableWidget(
                button("Raio -", x, 198, 60, 20, b -> changeRadius(-4))
            );
            radiusButton = button(
                "Raio: " + Math.round(autoCfg.radius),
                x + 64,
                198,
                132,
                20,
                b -> changeRadius(4)
            );
            addRenderableWidget(radiusButton);
            addRenderableWidget(
                button("Raio +", x + 200, 198, 60, 20, b -> changeRadius(4))
            );
            addRenderableWidget(
                button("Parar tudo (emergencia)", x, 226, w, 20, b -> sendPanic())
            );
        } else if (tab.equals("baus")) {
            addRenderableWidget(
                button("Adicionar bau olhando: deposito", x, 78, w, 20, b -> linkChest("deposit"))
            );
            addRenderableWidget(
                button("Adicionar bau olhando: retirada", x, 106, w, 20, b -> linkChest("source"))
            );
            addRenderableWidget(
                button("Limpar baus vinculados", x, 134, w, 20, b -> {
                    autoCfg.clearChests();
                    autoCfg.save();
                    sendReload();
                    message = "Baus vinculados removidos.";
                })
            );
        }
    }

    private Button taskToggle(
        String label, int x, int y, boolean initial, java.util.function.Consumer<Boolean> setter
    ) {
        final boolean[] value = {initial};
        return button(label + ": " + onOff(initial), x, y, 126, 20, b -> {
            value[0] = !value[0];
            setter.accept(value[0]);
            b.setMessage(Component.literal(label + ": " + onOff(value[0])));
        });
    }

    private static String skinLabel(String name) {
        return name == null || name.isBlank() ? "(padrao do Minecraft)" : name;
    }

    private void setBaseHere() {
        if (this.minecraft == null || this.minecraft.player == null) {
            message = "Entre em um mundo primeiro.";
            return;
        }
        BlockPos pos = this.minecraft.player.blockPosition();
        autoCfg.baseX = pos.getX();
        autoCfg.baseY = pos.getY();
        autoCfg.baseZ = pos.getZ();
        autoCfg.baseDimension = this.minecraft.player.level().dimension().location().toString();
        message = "Base: " + pos.getX() + ", " + pos.getY() + ", " + pos.getZ();
    }

    private void changeRadius(int delta) {
        autoCfg.radius = Math.max(4.0, Math.min(48.0, autoCfg.radius + delta));
        if (radiusButton != null) {
            radiusButton.setMessage(Component.literal("Raio: " + Math.round(autoCfg.radius)));
        }
    }

    private void linkChest(String mode) {
        if (this.minecraft == null || this.minecraft.player == null || this.minecraft.level == null) {
            message = "Entre em um mundo primeiro.";
            return;
        }
        HitResult hit = this.minecraft.hitResult;
        if (!(hit instanceof BlockHitResult blockHit)) {
            message = "Olhe para um bau ou barril (ate 5 blocos).";
            return;
        }
        BlockPos pos = blockHit.getBlockPos();
        BlockState state = this.minecraft.level.getBlockState(pos);
        if (!(state.getBlock() instanceof ChestBlock) && !(state.getBlock() instanceof BarrelBlock)) {
            message = "O bloco olhado nao e um bau/barril.";
            return;
        }
        String dim = this.minecraft.player.level().dimension().location().toString();
        boolean added = autoCfg.addChestAt(dim, pos, mode);
        autoCfg.save();
        sendReload();
        message = added
            ? "Bau vinculado (" + (mode.equals("deposit") ? "deposito" : "retirada") + ")."
            : "Esse bau ja estava vinculado ou o limite foi atingido.";
    }

    private void sendPanic() {
        if (ClientPlayNetworking.canSend(MikoActionPayload.TYPE)) {
            ClientPlayNetworking.send(new MikoActionPayload("panic"));
            message = "Parada de emergencia enviada.";
        } else {
            message = "Sem conexao com o servidor.";
        }
    }

    private void sendReload() {
        if (ClientPlayNetworking.canSend(MikoActionPayload.TYPE)) {
            ClientPlayNetworking.send(new MikoActionPayload("reload"));
        }
    }

    private void saveAll(boolean notify) {
        if (tab.equals("geral")) {
            if (hostBox != null) {
                bridge.host = hostBox.getValue().trim();
            }
            if (portBox != null) {
                try {
                    bridge.port = Math.max(1, Math.min(65535, Integer.parseInt(portBox.getValue().trim())));
                } catch (NumberFormatException ignored) {
                    bridge.port = 8781;
                }
            }
            if (tokenBox != null) {
                bridge.token = tokenBox.getValue().trim();
            }
            if (clientIdBox != null) {
                bridge.clientId = clientIdBox.getValue().trim();
            }
            if (fakeNameBox != null) {
                bridge.fakePlayerName = fakeNameBox.getValue().trim();
            }
        } else if (tab.equals("aparencia")) {
            if (!skins.isEmpty()) {
                clientCfg.skinFile = skins.get(Math.floorMod(skinIndex, skins.size()));
            }
        }
        bridge.save();
        clientCfg.save();
        autoCfg.save();
        MikoBridgeClientMod.applyConfigs(clientCfg, bridge);
        sendReload();
        if (notify) {
            message = "Configuracoes salvas.";
        }
    }

    private void switchTab(String next) {
        saveAll(false);
        if (this.minecraft != null) {
            this.minecraft.setScreen(new MikoOptionsScreen(parent, next));
        }
    }

    @Override
    public void onClose() {
        saveAll(false);
        if (this.minecraft != null) {
            this.minecraft.setScreen(parent);
        }
    }

    @Override
    public void render(GuiGraphics graphics, int mouseX, int mouseY, float delta) {
        this.renderBackground(graphics, mouseX, mouseY, delta);
        super.render(graphics, mouseX, mouseY, delta);
        graphics.drawCenteredString(this.font, this.title, this.width / 2, 10, 0xFFFFFFFF);
        int x = contentX();
        if (tab.equals("geral")) {
            label(graphics, "Host (127.0.0.1)", x, 64);
            label(graphics, "Porta da ponte (8781)", x, 100);
            label(graphics, "Token (painel Modo Jogo)", x, 136);
            label(graphics, "Client ID", x, 172);
            label(graphics, "Nome do fake player", x, 208);
        } else if (tab.equals("aparencia")) {
            label(graphics, "Skins locais em config/miko-skins (PNG 64x64)", x, 66);
            label(graphics, "Skins visiveis apenas para quem tem o mod Miko Bridge", x, 190);
        } else if (tab.equals("voz")) {
            label(graphics, "Usa o TTS configurado na Miko (Kokoro miko_final_c) em WAV", x, 68);
        } else if (tab.equals("automacao")) {
            String base = autoCfg.hasBase()
                ? autoCfg.baseX + ", " + autoCfg.baseY + ", " + autoCfg.baseZ
                : "(posicao da Miko)";
            label(graphics, "Base: " + base, x, 252);
            label(graphics, "O modo Jogador virtual e recomendado na Miko", x, 264);
        } else if (tab.equals("baus")) {
            label(graphics, "Baus vinculados: " + autoCfg.chests.size() + " (max 24)", x, 64);
            int y = 166;
            int shown = 0;
            for (MikoAutomationConfig.ChestLink link : autoCfg.chests) {
                if (shown >= 6) {
                    break;
                }
                String mode = link.mode.equals("deposit") ? "deposito" : "retirada";
                label(
                    graphics,
                    " - " + link.x + ", " + link.y + ", " + link.z + " (" + mode + ")",
                    x,
                    y
                );
                y += 12;
                shown++;
            }
            if (autoCfg.chests.isEmpty()) {
                label(graphics, "Nenhum bau vinculado ainda.", x, y);
            }
        }
        if (message != null && !message.isBlank()) {
            graphics.drawCenteredString(this.font, message, this.width / 2, this.height - 72, 0xFFFFCC55);
        }
    }

    private void label(GuiGraphics graphics, String text, int x, int y) {
        graphics.drawString(this.font, text, x, y, 0xFFB8A8CC);
    }
}
