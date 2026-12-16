package com.miko.bridge;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import java.text.Normalizer;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec2;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public final class MikoGameController {
    private static final Logger LOGGER = LoggerFactory.getLogger("miko-bridge");
    private static final Gson GSON = new Gson();

    private enum Task {
        IDLE,
        FOLLOW,
        COME,
        GUARD,
        COLLECT,
        ATTACK,
        BREAK
    }

    private final MikoConfig config;
    private final MikoBridgeClient bridge;
    private MinecraftServer server;
    private Task task = Task.IDLE;
    private Vec3 guardPos;
    private int targetEntityId = -1;
    private BlockPos breakPos;
    private BlockState breakExpected;
    private String pendingResultCommandId;
    private String pendingResultAction = "";
    private int taskTicks = 0;
    private int lastLookTick = -100;
    private int lastJumpTick = -100;
    private boolean moving = false;
    private boolean attacking = false;
    private int lastHp = -1;
    private boolean lastFakePresent = false;
    private boolean warnedSpawn = false;
    private boolean warnedCommand = false;
    private boolean loggedDeath = false;
    private final Deque<String> recentChat = new ArrayDeque<>();
    private final Map<String, String> itemAliases = Map.ofEntries(
        Map.entry("maca", "apple"),
        Map.entry("tocha", "torch"),
        Map.entry("pao", "bread"),
        Map.entry("pedra", "stone"),
        Map.entry("terra", "dirt"),
        Map.entry("madeira", "oak_planks"),
        Map.entry("carvao", "coal"),
        Map.entry("espada", "sword"),
        Map.entry("picareta", "pickaxe"),
        Map.entry("machado", "axe"),
        Map.entry("pa", "shovel"),
        Map.entry("enxada", "hoe"),
        Map.entry("arco", "bow"),
        Map.entry("escudo", "shield")
    );

    public MikoGameController(MikoConfig config, MikoBridgeClient bridge) {
        this.config = config;
        this.bridge = bridge;
    }

    public void onServerStarted(MinecraftServer server) {
        this.server = server;
        bridge.onServerStarted(server);
    }

    public void onServerStopping() {
        stopActions();
        bridge.onServerStopping();
        server = null;
    }

    public void onPlayerJoin(ServerPlayer player) {
        if (server == null) {
            return;
        }
        if (config.autoSpawnFakePlayer && fakePlayer() == null) {
            server.execute(() -> ensureFakePlayer(player, false));
        }
    }

    public void onChat(ServerPlayer sender, String content) {
        if (sender == null) {
            return;
        }
        String name = sender.getGameProfile().getName();
        if (name.equalsIgnoreCase(config.fakePlayerName)) {
            return;
        }
        String clean = content == null ? "" : content.replaceAll("[\\p{Cntrl}]", " ").trim();
        if (clean.isEmpty()) {
            return;
        }
        if (clean.length() > 200) {
            clean = clean.substring(0, 200);
        }
        rememberChat("<" + name + "> " + clean);
        boolean mention = mentionsMiko(clean);
        JsonObject data = new JsonObject();
        data.addProperty("sender", name);
        data.addProperty("message", clean);
        data.addProperty("mention", mention);
        JsonObject event = new JsonObject();
        event.addProperty("type", mention ? "chat_mention" : "chat");
        event.addProperty("text", "<" + name + ">: " + clean);
        event.add("data", data);
        bridge.queueEvent(event);
    }

    private static boolean mentionsMiko(String message) {
        if (message == null || message.isBlank()) {
            return false;
        }
        String lower = message.toLowerCase(Locale.ROOT);
        return lower.matches("(?s).*(^|[^a-z0-9])@?miko([^a-z0-9]|$).*");
    }

    public void onServerTick(MinecraftServer server) {
        if (this.server == null) {
            this.server = server;
        }
        ServerPlayer fake = fakePlayer();
        boolean present = fake != null;
        if (present != lastFakePresent) {
            lastFakePresent = present;
            loggedDeath = false;
            lastHp = present ? Math.round(fake.getHealth()) : -1;
            if (present) {
                emitEvent("fake_spawned", "O fake player " + config.fakePlayerName + " entrou no jogo.");
            } else if (warnedSpawn) {
                emitEvent("fake_left", "O fake player " + config.fakePlayerName + " saiu do jogo.");
            }
        }
        if (present) {
            int hp = Math.round(fake.getHealth());
            if (hp <= 0 && !loggedDeath) {
                loggedDeath = true;
                emitEvent("death", "O fake player " + config.fakePlayerName + " morreu.");
            } else if (lastHp >= 0 && hp < lastHp) {
                emitEvent("damage", config.fakePlayerName + " levou dano (vida " + hp + ").");
            }
            lastHp = hp;
            updateTask(server, fake);
        } else if (task != Task.IDLE) {
            cancelTask("fake player ausente");
            stopActions();
        }
        if (server.getTickCount() % 4 == 0) {
            bridge.setStateJson(buildStateJson(fake));
        }
    }

    public void executeCommand(JsonObject command) {
        if (command == null) {
            return;
        }
        String id = str(command.get("id"));
        String action = str(command.get("action")).toLowerCase(Locale.ROOT);
        JsonObject params = command.has("params") && command.get("params").isJsonObject()
            ? command.getAsJsonObject("params")
            : new JsonObject();
        if (id.isEmpty() || action.isEmpty()) {
            return;
        }
        if (server == null) {
            bridge.queueResult(id, action, false, "servidor do Minecraft indisponível");
            return;
        }
        if (action.equals("say")) {
            String text = str(params.get("text")).trim();
            if (text.isEmpty()) {
                bridge.queueResult(id, action, false, "Escreva o que a Miko deve falar.");
                return;
            }
            if (text.length() > 250) {
                text = text.substring(0, 250);
            }
            sendChatAsMiko(text);
            bridge.queueResult(id, action, true, "Miko disse no chat: " + text);
            return;
        }
        ServerPlayer fake = fakePlayer();
        if (fake == null) {
            fake = ensureFakePlayer(firstHumanPlayer(), true);
        }
        if (fake == null) {
            bridge.queueResult(
                id,
                action,
                false,
                "O fake player " + config.fakePlayerName
                    + " não está no jogo. Instale o Carpet Mod e entre no mundo."
            );
            return;
        }
        if (!fake.isAlive() && !action.equals("stop")) {
            bridge.queueResult(id, action, false, "O fake player " + config.fakePlayerName + " está morto.");
            return;
        }
        switch (action) {
            case "follow_player" -> {
                beginTask(Task.FOLLOW);
                bridge.queueResult(id, action, true, "Miko está seguindo o jogador.");
            }
            case "come_here" -> {
                beginTask(Task.COME);
                bridge.queueResult(id, action, true, "Miko está vindo até você.");
            }
            case "stop" -> {
                beginTask(Task.IDLE);
                runPlayer("stop");
                bridge.queueResult(id, action, true, "Miko parou e ficou esperando.");
            }
            case "guard_area" -> {
                beginTask(Task.GUARD);
                guardPos = fake.position();
                bridge.queueResult(id, action, true, "Miko está guardando a área.");
            }
            case "collect_nearby_items" -> {
                ItemEntity item = nearestItem(fake, 12.0);
                if (item == null) {
                    bridge.queueResult(id, action, true, "Não há itens por perto.");
                } else {
                    beginTask(Task.COLLECT);
                    bridge.queueResult(id, action, true, "Miko está coletando itens por perto.");
                }
            }
            case "attack_hostile" -> {
                String wanted = normalize(str(params.get("target")));
                LivingEntity target = nearestEnemy(fake, 16.0, wanted);
                if (target == null) {
                    bridge.queueResult(id, action, true, "Não há mobs hostis por perto.");
                } else {
                    beginTask(Task.ATTACK);
                    targetEntityId = target.getId();
                    bridge.queueResult(
                        id,
                        action,
                        true,
                        "Miko está atacando " + target.getName().getString() + "."
                    );
                }
            }
            case "use_item" -> {
                String query = str(params.get("item")).trim();
                if (query.isEmpty()) {
                    bridge.queueResult(id, action, false, "Informe o item da hotbar.");
                    return;
                }
                int slot = findHotbarSlot(fake, query);
                if (slot < 0) {
                    bridge.queueResult(id, action, false, "Miko não tem \"" + query + "\" na hotbar.");
                    return;
                }
                ItemStack stack = fake.getInventory().getItem(slot);
                runPlayer("hotbar " + (slot + 1));
                runPlayer("use once");
                bridge.queueResult(
                    id,
                    action,
                    true,
                    "Miko usou " + itemLabel(stack) + "."
                );
            }
            case "place_block" -> {
                String query = str(params.get("block")).trim();
                if (query.isEmpty()) {
                    query = "tocha";
                }
                int slot = findHotbarSlot(fake, query);
                if (slot < 0) {
                    bridge.queueResult(id, action, false, "Miko não tem \"" + query + "\" na hotbar.");
                    return;
                }
                Vec3 target = readVec3(params);
                if (target == null) {
                    target = fake.getEyePosition().add(fake.getLookAngle().scale(3.0));
                }
                lookAt(fake, target, true);
                ItemStack stack = fake.getInventory().getItem(slot);
                runPlayer("hotbar " + (slot + 1));
                runPlayer("use once");
                bridge.queueResult(
                    id,
                    action,
                    true,
                    "Miko tentou colocar " + itemLabel(stack) + "."
                );
            }
            case "break_block" -> handleBreakCommand(id, action, fake, params);
            default -> bridge.queueResult(id, action, false, "Ação não suportada pelo mod: " + action);
        }
    }

    private void handleBreakCommand(
        String commandId,
        String action,
        ServerPlayer fake,
        JsonObject params
    ) {
        BlockPos target = null;
        Vec3 explicit = readVec3(params);
        if (explicit != null) {
            target = BlockPos.containing(explicit);
        } else {
            HitResult hit = fake.pick(5.0D, 0.0F, false);
            if (hit instanceof BlockHitResult blockHit) {
                target = blockHit.getBlockPos();
            }
        }
        if (target == null) {
            bridge.queueResult(commandId, action, false, "Nada para quebrar à frente.");
            return;
        }
        ServerLevel level = (ServerLevel) fake.level();
        BlockState state = level.getBlockState(target);
        if (state.isAir()) {
            bridge.queueResult(commandId, action, false, "Não há bloco nessa posição.");
            return;
        }
        if (state.getDestroySpeed(level, target) < 0.0F) {
            bridge.queueResult(commandId, action, false, "Esse bloco é indestrutível.");
            return;
        }
        beginTask(Task.BREAK);
        breakPos = target;
        breakExpected = state;
        pendingResultCommandId = commandId;
        pendingResultAction = action;
        lookAt(fake, Vec3.atCenterOf(target), true);
        runPlayer("attack continuous");
        attacking = true;
    }

    private void updateTask(MinecraftServer server, ServerPlayer fake) {
        int now = server.getTickCount();
        switch (task) {
            case IDLE -> {
                if (moving || attacking) {
                    stopActions();
                }
            }
            case FOLLOW, COME -> updateFollow(fake, now);
            case GUARD -> updateGuard(fake, now);
            case COLLECT -> updateCollect(fake, now);
            case ATTACK -> updateAttack(fake, now);
            case BREAK -> updateBreak(fake, now);
        }
        if (task != Task.IDLE) {
            taskTicks++;
        }
    }

    private void updateFollow(ServerPlayer fake, int now) {
        ServerPlayer target = nearestHuman(fake);
        if (target == null) {
            if (task == Task.COME) {
                finishTask();
                stopActions();
            } else if (moving) {
                stopActions();
            }
            return;
        }
        double distance = fake.distanceTo(target);
        double stopDistance = task == Task.COME ? 2.2 : 3.0;
        if (distance <= stopDistance) {
            stopActions();
            if (task == Task.COME) {
                finishTask();
            }
            return;
        }
        lookAt(fake, target.getEyePosition(), false);
        if (!moving) {
            runPlayer("move forward");
            moving = true;
        }
        if (fake.horizontalCollision && fake.onGround() && now - lastJumpTick > 10) {
            runPlayer("jump once");
            lastJumpTick = now;
        }
    }

    private void updateGuard(ServerPlayer fake, int now) {
        if (guardPos == null) {
            guardPos = fake.position();
        }
        LivingEntity enemy = nearestEnemy(fake, 8.0, "");
        if (enemy != null) {
            if (moving) {
                runPlayer("stop");
                moving = false;
                attacking = false;
            }
            lookAt(fake, enemy.getEyePosition(), false);
            if (!attacking) {
                runPlayer("attack interval 10");
                attacking = true;
            }
            return;
        }
        if (attacking) {
            stopActions();
        }
        if (fake.position().distanceTo(guardPos) > 2.5) {
            lookAt(fake, guardPos, false);
            if (!moving) {
                runPlayer("move forward");
                moving = true;
            }
            if (fake.horizontalCollision && fake.onGround() && now - lastJumpTick > 10) {
                runPlayer("jump once");
                lastJumpTick = now;
            }
        } else if (moving) {
            runPlayer("stop");
            moving = false;
        }
    }

    private void updateCollect(ServerPlayer fake, int now) {
        ItemEntity item = nearestItem(fake, 12.0);
        if (item == null) {
            stopActions();
            finishTask();
            return;
        }
        lookAt(fake, item.position().add(0.0, 0.2, 0.0), false);
        if (!moving) {
            runPlayer("move forward");
            moving = true;
        }
        if (fake.horizontalCollision && fake.onGround() && now - lastJumpTick > 10) {
            runPlayer("jump once");
            lastJumpTick = now;
        }
        if (taskTicks > 240) {
            stopActions();
            finishTask();
        }
    }

    private void updateAttack(ServerPlayer fake, int now) {
        Entity target = null;
        if (targetEntityId >= 0) {
            target = ((ServerLevel) fake.level()).getEntity(targetEntityId);
        }
        if (!isValidTarget(target, fake)) {
            target = nearestEnemy(fake, 16.0, "");
            if (target instanceof LivingEntity living) {
                targetEntityId = living.getId();
            }
        }
        if (target == null) {
            stopActions();
            finishTask();
            return;
        }
        double distance = fake.distanceTo(target);
        if (distance > 26.0) {
            stopActions();
            finishTask();
            return;
        }
        lookAt(fake, target.getEyePosition(), false);
        if (!attacking) {
            runPlayer("attack continuous");
            attacking = true;
        }
        if (distance > 2.5) {
            if (!moving) {
                runPlayer("move forward");
                moving = true;
            }
            if (fake.horizontalCollision && fake.onGround() && now - lastJumpTick > 10) {
                runPlayer("jump once");
                lastJumpTick = now;
            }
        } else if (moving) {
            runPlayer("stop");
            moving = false;
            attacking = false;
            runPlayer("attack continuous");
            attacking = true;
        }
        if (taskTicks > 400) {
            stopActions();
            finishTask();
        }
    }

    private void updateBreak(ServerPlayer fake, int now) {
        if (breakPos == null || pendingResultCommandId == null) {
            finishTask();
            return;
        }
        BlockState current = fake.level().getBlockState(breakPos);
        boolean broken = current.isAir() || !current.equals(breakExpected);
        if (broken) {
            stopActions();
            String commandId = pendingResultCommandId;
            String action = pendingResultAction;
            pendingResultCommandId = null;
            pendingResultAction = "";
            finishTask();
            bridge.queueResult(commandId, action, true, "Bloco quebrado.");
            return;
        }
        lookAt(fake, Vec3.atCenterOf(breakPos), false);
        if (!attacking) {
            runPlayer("attack continuous");
            attacking = true;
        }
        if (taskTicks > 120) {
            stopActions();
            String commandId = pendingResultCommandId;
            String action = pendingResultAction;
            pendingResultCommandId = null;
            pendingResultAction = "";
            finishTask();
            bridge.queueResult(commandId, action, false, "Não consegui quebrar o bloco a tempo.");
        }
    }

    private void beginTask(Task next) {
        if (pendingResultCommandId != null) {
            bridge.queueResult(
                pendingResultCommandId,
                pendingResultAction,
                false,
                "Interrompido por uma nova ação."
            );
            pendingResultCommandId = null;
            pendingResultAction = "";
        }
        stopActions();
        task = next;
        taskTicks = 0;
        guardPos = null;
        targetEntityId = -1;
        breakPos = null;
        breakExpected = null;
        lastLookTick = -100;
        lastJumpTick = -100;
    }

    private void finishTask() {
        task = Task.IDLE;
        taskTicks = 0;
        guardPos = null;
        targetEntityId = -1;
        breakPos = null;
        breakExpected = null;
    }

    private void cancelTask(String reason) {
        if (pendingResultCommandId != null) {
            bridge.queueResult(pendingResultCommandId, pendingResultAction, false, reason);
            pendingResultCommandId = null;
            pendingResultAction = "";
        }
        task = Task.IDLE;
        taskTicks = 0;
        guardPos = null;
        targetEntityId = -1;
        breakPos = null;
        breakExpected = null;
    }

    private void stopActions() {
        if (moving || attacking) {
            runPlayer("stop");
            moving = false;
            attacking = false;
        }
    }

    private void lookAt(ServerPlayer fake, Vec3 target, boolean force) {
        if (server == null || target == null) {
            return;
        }
        int now = server.getTickCount();
        if (force || now - lastLookTick >= 8) {
            runPlayer(
                String.format(
                    Locale.ROOT,
                    "look at %.2f %.2f %.2f",
                    target.x,
                    target.y,
                    target.z
                )
            );
            lastLookTick = now;
        }
    }

    private boolean runPlayer(String arguments) {
        if (server == null) {
            return false;
        }
        final boolean[] success = {false};
        final int[] resultCode = {0};
        CommandSourceStack source = server.createCommandSourceStack()
            .withPermission(4)
            .withSuppressedOutput()
            .withCallback((ok, result) -> {
                success[0] = ok;
                resultCode[0] = result;
            });
        try {
            server.getCommands().performPrefixedCommand(
                source,
                "player " + config.fakePlayerName + " " + arguments
            );
        } catch (Exception exc) {
            LOGGER.warn("Falha no comando /player {}: {}", arguments, exc.getMessage());
            reportCommandFailure(arguments, exc.getMessage());
            return false;
        }
        if (!success[0]) {
            LOGGER.warn(
                "Comando /player {} não teve sucesso (resultado {}). O Carpet está ativo e /carpet commandPlayer true?",
                arguments,
                resultCode[0]
            );
            reportCommandFailure(arguments, "resultado " + resultCode[0]);
            return false;
        }
        warnedCommand = false;
        return true;
    }

    private void reportCommandFailure(String arguments, String detail) {
        if (warnedCommand) {
            return;
        }
        warnedCommand = true;
        emitEvent(
            "command_error",
            "Não consegui executar /player " + config.fakePlayerName + " " + arguments
                + " (" + detail + "). Verifique o Carpet Mod e /carpet commandPlayer true."
        );
    }

    private ServerPlayer ensureFakePlayer(ServerPlayer anchor, boolean announceError) {
        ServerPlayer existing = fakePlayer();
        if (existing != null) {
            return existing;
        }
        if (server == null) {
            return null;
        }
        if (anchor == null) {
            if (announceError && !warnedSpawn) {
                warnedSpawn = true;
                LOGGER.warn(
                    "Fake player {} não existe e não há jogador humano online para ancorar o spawn.",
                    config.fakePlayerName
                );
            }
            return null;
        }
        Vec3 spawnPos = anchor.position().add(1.0, 0.0, 0.0);
        CommandSourceStack source = server.createCommandSourceStack()
            .withEntity(anchor)
            .withPermission(4)
            .withSuppressedOutput()
            .withLevel((ServerLevel) anchor.level())
            .withPosition(spawnPos)
            .withRotation(new Vec2(anchor.getXRot(), anchor.getYRot()));
        try {
            server.getCommands().performPrefixedCommand(
                source,
                "player " + config.fakePlayerName + " spawn"
            );
        } catch (Exception exc) {
            LOGGER.warn("Não consegui spawnar o fake player: {}", exc.getMessage());
        }
        ServerPlayer created = fakePlayer();
        if (created == null) {
            if (!warnedSpawn) {
                warnedSpawn = true;
                LOGGER.warn(
                    "Fake player {} não apareceu. O Carpet Mod está instalado? (comando /player)",
                    config.fakePlayerName
                );
                emitEvent(
                    "spawn_error",
                    "Não consegui criar o fake player " + config.fakePlayerName
                        + ". Instale o Carpet Mod no Fabric."
                );
            }
        } else {
            warnedSpawn = false;
        }
        return created;
    }

    private ServerPlayer fakePlayer() {
        if (server == null) {
            return null;
        }
        return server.getPlayerList().getPlayerByName(config.fakePlayerName);
    }

    private ServerPlayer firstHumanPlayer() {
        if (server == null) {
            return null;
        }
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (
                !player.getGameProfile().getName().equalsIgnoreCase(config.fakePlayerName)
                    && !player.isSpectator()
            ) {
                return player;
            }
        }
        return null;
    }

    private ServerPlayer nearestHuman(ServerPlayer fake) {
        if (server == null) {
            return null;
        }
        ServerPlayer best = null;
        double bestDistance = Double.MAX_VALUE;
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (player == fake || player.getGameProfile().getName().equalsIgnoreCase(config.fakePlayerName)) {
                continue;
            }
            if (player.isSpectator()) {
                continue;
            }
            double distance = fake.distanceTo(player);
            if (distance < bestDistance) {
                bestDistance = distance;
                best = player;
            }
        }
        return best;
    }

    private LivingEntity nearestEnemy(ServerPlayer fake, double range, String wanted) {
        ServerLevel level = (ServerLevel) fake.level();
        AABB box = fake.getBoundingBox().inflate(range);
        List<Entity> entities = new ArrayList<>(
            level.getEntities(fake, box, entity -> entity instanceof Enemy && entity instanceof LivingEntity && entity.isAlive())
        );
        if (!wanted.isEmpty()) {
            entities.removeIf(entity -> {
                String type = BuiltInRegistries.ENTITY_TYPE.getKey(entity.getType()).getPath();
                String name = normalize(entity.getName().getString());
                return !type.contains(wanted) && !name.contains(wanted);
            });
        }
        Entity nearest = entities.stream()
            .min(Comparator.comparingDouble(fake::distanceTo))
            .orElse(null);
        return nearest instanceof LivingEntity living ? living : null;
    }

    private ItemEntity nearestItem(ServerPlayer fake, double range) {
        ServerLevel level = (ServerLevel) fake.level();
        AABB box = fake.getBoundingBox().inflate(range);
        List<ItemEntity> items = level.getEntitiesOfClass(
            ItemEntity.class,
            box,
            entity -> entity.isAlive() && !entity.getItem().isEmpty()
        );
        return items.stream()
            .min(Comparator.comparingDouble(fake::distanceTo))
            .orElse(null);
    }

    private boolean isValidTarget(Entity target, ServerPlayer fake) {
        if (!(target instanceof LivingEntity living) || !living.isAlive()) {
            return false;
        }
        if (!(target instanceof Enemy) || target instanceof ServerPlayer) {
            return false;
        }
        return fake.distanceTo(target) <= 26.0;
    }

    private int findHotbarSlot(ServerPlayer fake, String query) {
        String wanted = normalize(query);
        if (wanted.startsWith("minecraft:")) {
            wanted = wanted.substring("minecraft:".length());
        }
        String alias = itemAliases.getOrDefault(wanted, wanted);
        Inventory inventory = fake.getInventory();
        int limit = Math.min(9, inventory.getContainerSize());
        for (int slot = 0; slot < limit; slot++) {
            ItemStack stack = inventory.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            ResourceLocation key = BuiltInRegistries.ITEM.getKey(stack.getItem());
            String path = key.getPath();
            String fullId = key.toString();
            String name = normalize(stack.getHoverName().getString());
            if (
                path.equals(alias)
                    || path.contains(alias)
                    || fullId.equals(wanted)
                    || name.contains(wanted)
                    || name.contains(alias)
            ) {
                return slot;
            }
        }
        return -1;
    }

    private static String itemLabel(ItemStack stack) {
        ResourceLocation key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return key.getPath().replace('_', ' ');
    }

    private static String normalize(String value) {
        if (value == null) {
            return "";
        }
        String normalized = Normalizer.normalize(value, Normalizer.Form.NFD)
            .replaceAll("\\p{M}", "")
            .toLowerCase(Locale.ROOT)
            .trim();
        return normalized.replace("minecraft:", "");
    }

    private static Vec3 readVec3(JsonObject params) {
        if (params == null || !params.has("x") || !params.has("y") || !params.has("z")) {
            return null;
        }
        try {
            return new Vec3(
                params.get("x").getAsDouble(),
                params.get("y").getAsDouble(),
                params.get("z").getAsDouble()
            );
        } catch (RuntimeException exc) {
            return null;
        }
    }

    private void sendChatAsMiko(String text) {
        if (server == null) {
            return;
        }
        JsonArray parts = new JsonArray();
        JsonObject prefix = new JsonObject();
        prefix.addProperty("text", "<" + config.fakePlayerName + "> ");
        prefix.addProperty("color", "aqua");
        JsonObject body = new JsonObject();
        body.addProperty("text", text);
        parts.add(prefix);
        parts.add(body);
        CommandSourceStack source = server.createCommandSourceStack()
            .withPermission(4)
            .withSuppressedOutput();
        try {
            server.getCommands().performPrefixedCommand(
                source,
                "tellraw @a " + GSON.toJson(parts)
            );
            rememberChat("<" + config.fakePlayerName + "> " + text);
        } catch (Exception exc) {
            LOGGER.debug("Falha ao enviar tellraw: {}", exc.getMessage());
        }
    }

    private void rememberChat(String line) {
        recentChat.addLast(line);
        while (recentChat.size() > 8) {
            recentChat.removeFirst();
        }
    }

    private void emitEvent(String type, String text) {
        JsonObject event = new JsonObject();
        event.addProperty("type", type);
        event.addProperty("text", text);
        bridge.queueEvent(event);
    }

    private String buildStateJson(ServerPlayer fake) {
        JsonObject root = new JsonObject();
        root.addProperty("online", fake != null);
        root.addProperty("task", task.name().toLowerCase(Locale.ROOT));
        JsonObject self = new JsonObject();
        self.addProperty("name", config.fakePlayerName);
        JsonArray inventory = new JsonArray();
        JsonArray hostiles = new JsonArray();
        JsonArray groundItems = new JsonArray();
        JsonArray players = new JsonArray();
        if (fake != null) {
            self.addProperty("hp", round1(fake.getHealth()));
            self.addProperty("max_hp", round1(fake.getMaxHealth()));
            self.addProperty("food", fake.getFoodData().getFoodLevel());
            self.addProperty("following", task == Task.FOLLOW || task == Task.COME);
            self.addProperty("guarding", task == Task.GUARD);
            self.add("position", positionJson(fake.position()));
            Inventory inv = fake.getInventory();
            Map<String, Integer> counts = new LinkedHashMap<>();
            int limit = Math.min(36, inv.getContainerSize());
            for (int slot = 0; slot < limit; slot++) {
                ItemStack stack = inv.getItem(slot);
                if (stack.isEmpty()) {
                    continue;
                }
                String path = BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath();
                counts.merge(path, stack.getCount(), Integer::sum);
            }
            for (Map.Entry<String, Integer> entry : counts.entrySet()) {
                JsonObject item = new JsonObject();
                item.addProperty("name", entry.getKey());
                item.addProperty("count", entry.getValue());
                inventory.add(item);
            }
            ServerLevel level = (ServerLevel) fake.level();
            AABB box = fake.getBoundingBox().inflate(16.0);
            List<Entity> enemies = level.getEntities(
                fake,
                box,
                entity -> entity instanceof Enemy && entity instanceof LivingEntity && entity.isAlive()
            );
            enemies.sort(Comparator.comparingDouble(fake::distanceTo));
            for (Entity enemy : enemies.subList(0, Math.min(6, enemies.size()))) {
                JsonObject entry = new JsonObject();
                entry.addProperty("name", BuiltInRegistries.ENTITY_TYPE.getKey(enemy.getType()).getPath());
                entry.addProperty("distance", round1(fake.distanceTo(enemy)));
                hostiles.add(entry);
            }
            List<ItemEntity> items = level.getEntitiesOfClass(
                ItemEntity.class,
                box,
                entity -> entity.isAlive() && !entity.getItem().isEmpty()
            );
            items.sort(Comparator.comparingDouble(fake::distanceTo));
            for (ItemEntity itemEntity : items.subList(0, Math.min(6, items.size()))) {
                JsonObject entry = new JsonObject();
                ItemStack stack = itemEntity.getItem();
                entry.addProperty("name", BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath());
                entry.addProperty("count", stack.getCount());
                entry.addProperty("distance", round1(fake.distanceTo(itemEntity)));
                groundItems.add(entry);
            }
            if (server != null) {
                for (ServerPlayer player : server.getPlayerList().getPlayers()) {
                    if (player == fake || player.isSpectator()) {
                        continue;
                    }
                    JsonObject entry = new JsonObject();
                    entry.addProperty("name", player.getGameProfile().getName());
                    entry.addProperty("distance", round1(fake.distanceTo(player)));
                    players.add(entry);
                }
            }
        } else {
            self.addProperty("present", false);
        }
        root.add("self", self);
        root.add("inventory", inventory);
        JsonObject nearby = new JsonObject();
        nearby.add("hostiles", hostiles);
        nearby.add("items", groundItems);
        root.add("nearby", nearby);
        root.add("players", players);
        JsonArray chat = new JsonArray();
        for (String line : recentChat) {
            chat.add(line);
        }
        root.add("chat", chat);
        return GSON.toJson(root);
    }

    private static JsonObject positionJson(Vec3 position) {
        JsonObject obj = new JsonObject();
        obj.addProperty("x", round1(position.x));
        obj.addProperty("y", round1(position.y));
        obj.addProperty("z", round1(position.z));
        return obj;
    }

    private static double round1(double value) {
        return Math.round(value * 10.0) / 10.0;
    }

    private static String str(JsonElement element) {
        if (element == null || element.isJsonNull()) {
            return "";
        }
        try {
            return element.getAsString();
        } catch (RuntimeException exc) {
            return "";
        }
    }
}
