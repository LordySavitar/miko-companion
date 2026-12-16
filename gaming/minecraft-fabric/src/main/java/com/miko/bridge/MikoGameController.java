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
import java.util.Set;
import java.util.function.Predicate;
import net.fabricmc.fabric.api.networking.v1.ServerPlayNetworking;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.Container;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.animal.Animal;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.BarrelBlock;
import net.minecraft.world.level.block.BedBlock;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.ChestBlock;
import net.minecraft.world.level.block.CropBlock;
import net.minecraft.world.level.block.FarmBlock;
import net.minecraft.world.level.block.HorizontalDirectionalBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BedPart;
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

    private enum AutoTask {
        IDLE,
        CROP,
        ANIMAL,
        CHEST,
        SLEEP,
        EAT
    }

    private static final Set<String> SEED_ITEMS = Set.of(
        "wheat_seeds",
        "beetroot_seeds",
        "carrot",
        "potato"
    );
    private static final Set<String> ANIMAL_FOOD_ITEMS = Set.of(
        "wheat",
        "carrot",
        "potato",
        "beetroot",
        "wheat_seeds",
        "beetroot_seeds",
        "melon_seeds",
        "pumpkin_seeds"
    );
    private static final Set<String> DEPOSIT_ITEMS = Set.of(
        "wheat",
        "wheat_seeds",
        "carrot",
        "potato",
        "beetroot",
        "beetroot_seeds",
        "melon_slice",
        "pumpkin",
        "sugar_cane",
        "egg",
        "white_wool",
        "feather",
        "leather",
        "milk_bucket"
    );
    private static final Set<String> SELF_FOOD_ITEMS = Set.of(
        "bread",
        "apple",
        "baked_potato",
        "carrot",
        "potato",
        "cooked_beef",
        "cooked_porkchop",
        "cooked_chicken",
        "cooked_mutton",
        "cooked_cod",
        "cooked_salmon",
        "melon_slice",
        "sweet_berries",
        "beetroot",
        "golden_apple",
        "mushroom_stew",
        "rabbit_stew"
    );
    private static final Map<String, Integer> RESERVE_COUNTS = Map.of(
        "wheat_seeds", 16,
        "beetroot_seeds", 8,
        "carrot", 8,
        "potato", 8,
        "wheat", 8
    );

    private final MikoConfig config;
    private final MikoBridgeClient bridge;
    private volatile MikoAutomationConfig automation = MikoAutomationConfig.load();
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
    private boolean using = false;
    private AutoTask autoTask = AutoTask.IDLE;
    private boolean automationPaused = false;
    private int autoPhase = 0;
    private int autoCooldown = 0;
    private int autoTicks = 0;
    private BlockPos autoTargetPos;
    private int autoTargetEntityId = -1;
    private MikoAutomationConfig.ChestLink autoChestLink;
    private boolean autoPlantingOnly = false;
    private boolean autoOneShot = false;
    private boolean sleepAttempted = false;
    private boolean wasAnyHumanSleeping = false;
    private List<BlockPos> navPath;
    private int navIndex = 0;
    private BlockPos navGoal;
    private double navRange = 2.6;
    private int navStuckTicks = 0;
    private int navRepaths = 0;
    private Vec3 navLastPos;
    private int navLastProgressTick = 0;
    private final Map<String, Integer> autoStats = new LinkedHashMap<>();
    private String lastStatusText = "";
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

    public void reloadAutomationConfig() {
        automation = MikoAutomationConfig.load();
        automationPaused = false;
        cancelAutoJob("recarregar configuração");
        clearNavigation();
        stopActions();
    }

    public void reloadConfig() {
        config.reloadFromDisk();
    }

    public void handleClientAction(String action) {
        if (action == null) {
            return;
        }
        switch (action.toLowerCase(Locale.ROOT)) {
            case "panic" -> emergencyStop();
            case "reload" -> {
                config.reloadFromDisk();
                reloadAutomationConfig();
            }
            case "start_automation" -> {
                automation.enabled = true;
                automationPaused = false;
                automation.save();
                emitEvent("automation", "Automação da Miko ligada.");
            }
            case "stop_automation" -> {
                automation.enabled = false;
                automationPaused = false;
                automation.save();
                cancelAutoJob("automação desligada");
                clearNavigation();
                stopActions();
                emitEvent("automation", "Automação da Miko desligada.");
            }
            default -> LOGGER.debug("Ação de cliente desconhecida: {}", action);
        }
    }

    private void emergencyStop() {
        automationPaused = true;
        cancelAutoJob("parada de emergência");
        clearNavigation();
        cancelTask("parada de emergência");
        stopActions();
        runPlayer("stop");
        emitEvent("automation", "Parada de emergência: Miko pausou a automação.");
    }

    public void onServerStarted(MinecraftServer server) {
        this.server = server;
        automation = MikoAutomationConfig.load();
        bridge.onServerStarted(server);
    }

    public void onServerStopping() {
        cancelAutoJob("servidor encerrando");
        stopActions();
        clearNavigation();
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
            updateSleepState(server, fake);
            if (fake.isAlive() && task == Task.IDLE) {
                updateAutomation(server, fake, server.getTickCount());
            }
        } else {
            if (task != Task.IDLE) {
                cancelTask("fake player ausente");
            }
            cancelAutoJob("fake player ausente");
            clearNavigation();
            stopActions();
        }
        if (server.getTickCount() % 4 == 0) {
            bridge.setStateJson(buildStateJson(fake));
        }
        if (server.getTickCount() % 20 == 0) {
            broadcastStatus(server, fake);
        }
    }

    private void broadcastStatus(MinecraftServer server, ServerPlayer fake) {
        String status;
        if (fake == null) {
            status = "Miko fora do jogo";
        } else {
            String taskName = task != Task.IDLE
                ? task.name().toLowerCase(Locale.ROOT)
                : autoTask != AutoTask.IDLE
                    ? autoTask.name().toLowerCase(Locale.ROOT)
                    : automationPaused ? "pausada" : "livre";
            status = "Miko: " + taskName
                + " · vida " + Math.round(fake.getHealth())
                + " · fome " + fake.getFoodData().getFoodLevel();
            if (fake.isSleeping()) {
                status += " · dormindo";
            } else if (automation.enabled && !automationPaused) {
                status += " · cuidadora";
            }
        }
        if (status.equals(lastStatusText)) {
            return;
        }
        lastStatusText = status;
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (ServerPlayNetworking.canSend(player, MikoStatusPayload.TYPE)) {
                ServerPlayNetworking.send(player, new MikoStatusPayload(status));
            }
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
        if (action.equals("start_automation")) {
            handleClientAction("start_automation");
            bridge.queueResult(id, action, true, "Automação da Miko ligada.");
            return;
        }
        if (action.equals("stop_automation")) {
            handleClientAction("stop_automation");
            bridge.queueResult(id, action, true, "Automação da Miko desligada.");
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
        if (!fake.isAlive() && !action.equals("stop") && !action.equals("stop_automation")) {
            bridge.queueResult(id, action, false, "O fake player " + config.fakePlayerName + " está morto.");
            return;
        }
        boolean manualControl = switch (action) {
            case "follow_player", "come_here", "stop", "guard_area", "collect_nearby_items",
                "attack_hostile", "use_item", "place_block", "break_block", "tend_crops",
                "feed_animals", "manage_chests" -> true;
            default -> false;
        };
        if (manualControl) {
            cancelAutoJob("ação manual");
            clearNavigation();
            stopActions();
            autoCooldown = 20;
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
                emergencyStop();
                bridge.queueResult(id, action, true, "Miko parou e pausou a automação.");
            }
            case "tend_crops" -> {
                startOneShotAuto(AutoTask.CROP);
                bridge.queueResult(id, action, true, "Miko vai cuidar da plantação.");
            }
            case "feed_animals" -> {
                startOneShotAuto(AutoTask.ANIMAL);
                bridge.queueResult(id, action, true, "Miko vai alimentar os animais.");
            }
            case "manage_chests" -> {
                startOneShotAuto(AutoTask.CHEST);
                bridge.queueResult(id, action, true, "Miko vai gerenciar os baús vinculados.");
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
                if ((moving || attacking || using) && autoTask == AutoTask.IDLE) {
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
        cancelAutoJob("tarefa manual");
        clearNavigation();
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
        if (moving || attacking || using) {
            runPlayer("stop");
            moving = false;
            attacking = false;
            using = false;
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

    // ------------------------------------------------------------- automação

    private void stat(String key) {
        stat(key, 1);
    }

    private void stat(String key, int delta) {
        autoStats.merge(key, delta, Integer::sum);
    }

    private static String dimensionOf(ServerPlayer fake) {
        return ((ServerLevel) fake.level()).dimension().location().toString();
    }

    private BlockPos baseCenter(ServerPlayer fake) {
        if (automation.hasBase() && automation.baseDimension.equals(dimensionOf(fake))) {
            return new BlockPos(automation.baseX, automation.baseY, automation.baseZ);
        }
        return fake.blockPosition();
    }

    private static String stackPath(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return "";
        }
        return BuiltInRegistries.ITEM.getKey(stack.getItem()).getPath();
    }

    private static String itemName(ItemStack stack) {
        String path = stackPath(stack);
        return path.isEmpty() ? "item" : path.replace('_', ' ');
    }

    private int findInventorySlot(ServerPlayer fake, Predicate<ItemStack> predicate) {
        Inventory inventory = fake.getInventory();
        int limit = Math.min(36, inventory.getContainerSize());
        for (int slot = 0; slot < limit; slot++) {
            ItemStack stack = inventory.getItem(slot);
            if (!stack.isEmpty() && predicate.test(stack)) {
                return slot;
            }
        }
        return -1;
    }

    private int countItem(ServerPlayer fake, String path) {
        Inventory inventory = fake.getInventory();
        int limit = Math.min(36, inventory.getContainerSize());
        int total = 0;
        for (int slot = 0; slot < limit; slot++) {
            ItemStack stack = inventory.getItem(slot);
            if (!stack.isEmpty() && stackPath(stack).equals(path)) {
                total += stack.getCount();
            }
        }
        return total;
    }

    private int countItems(ServerPlayer fake, Set<String> paths) {
        int total = 0;
        for (String path : paths) {
            total += countItem(fake, path);
        }
        return total;
    }

    private boolean consumeOne(ServerPlayer fake, String path) {
        Inventory inventory = fake.getInventory();
        int limit = Math.min(36, inventory.getContainerSize());
        for (int slot = 0; slot < limit; slot++) {
            ItemStack stack = inventory.getItem(slot);
            if (!stack.isEmpty() && stackPath(stack).equals(path)) {
                stack.shrink(1);
                if (stack.isEmpty()) {
                    inventory.setItem(slot, ItemStack.EMPTY);
                }
                inventory.setChanged();
                return true;
            }
        }
        return false;
    }

    private void prepareHotbarSlot(ServerPlayer fake, int slot) {
        Inventory inventory = fake.getInventory();
        int target = slot;
        if (slot >= 9) {
            int empty = -1;
            for (int index = 0; index < 9; index++) {
                if (inventory.getItem(index).isEmpty()) {
                    empty = index;
                    break;
                }
            }
            if (empty < 0) {
                empty = 0;
            }
            ItemStack moving = inventory.getItem(slot);
            ItemStack replaced = inventory.getItem(empty);
            inventory.setItem(slot, replaced);
            inventory.setItem(empty, moving);
            inventory.setChanged();
            target = empty;
        }
        inventory.selected = Math.max(0, Math.min(8, target));
        runPlayer("hotbar " + (inventory.selected + 1));
    }

    private int addToInventory(ServerPlayer fake, ItemStack stack) {
        if (stack.isEmpty()) {
            return 0;
        }
        Inventory inventory = fake.getInventory();
        int limit = Math.min(36, inventory.getContainerSize());
        int original = stack.getCount();
        int remaining = original;
        for (int slot = 0; slot < limit && remaining > 0; slot++) {
            ItemStack current = inventory.getItem(slot);
            if (
                !current.isEmpty()
                    && ItemStack.isSameItemSameComponents(current, stack)
                    && current.getCount() < current.getMaxStackSize()
            ) {
                int add = Math.min(remaining, current.getMaxStackSize() - current.getCount());
                current.grow(add);
                remaining -= add;
                inventory.setItem(slot, current);
            }
        }
        for (int slot = 0; slot < limit && remaining > 0; slot++) {
            if (inventory.getItem(slot).isEmpty()) {
                int add = Math.min(remaining, stack.getMaxStackSize());
                ItemStack copy = stack.copy();
                copy.setCount(add);
                inventory.setItem(slot, copy);
                remaining -= add;
            }
        }
        if (remaining != original) {
            inventory.setChanged();
        }
        return original - remaining;
    }

    private void giveDrops(
        ServerPlayer fake, ServerLevel level, BlockPos pos, List<ItemStack> drops
    ) {
        for (ItemStack drop : drops) {
            if (drop == null || drop.isEmpty()) {
                continue;
            }
            ItemStack copy = drop.copy();
            int added = addToInventory(fake, copy);
            if (added < copy.getCount()) {
                ItemStack leftover = copy.copy();
                leftover.setCount(copy.getCount() - added);
                Block.popResource(level, pos, leftover);
            }
        }
    }

    private void clearNavigation() {
        navPath = null;
        navIndex = 0;
        navGoal = null;
        navStuckTicks = 0;
        navRepaths = 0;
        navLastPos = null;
        navLastProgressTick = 0;
    }

    private void cancelAutoJob(String reason) {
        if (
            autoTask != AutoTask.IDLE || autoOneShot || autoPhase != 0
                || autoTargetPos != null || autoChestLink != null
        ) {
            LOGGER.debug("Tarefa automática cancelada ({}): {}", reason, autoTask);
        }
        autoTask = AutoTask.IDLE;
        autoPhase = 0;
        autoTicks = 0;
        autoTargetPos = null;
        autoTargetEntityId = -1;
        autoChestLink = null;
        autoPlantingOnly = false;
        autoOneShot = false;
        clearNavigation();
    }

    private void finishAutoJob() {
        autoTask = AutoTask.IDLE;
        autoPhase = 0;
        autoTicks = 0;
        autoTargetPos = null;
        autoTargetEntityId = -1;
        autoChestLink = null;
        autoPlantingOnly = false;
        autoOneShot = false;
        clearNavigation();
        autoCooldown = 40;
    }

    private void startAutoJob(AutoTask next) {
        clearNavigation();
        stopActions();
        autoTask = next;
        autoPhase = 0;
        autoTicks = 0;
        autoTargetPos = null;
        autoTargetEntityId = -1;
        autoChestLink = null;
        autoPlantingOnly = false;
    }

    private void startOneShotAuto(AutoTask next) {
        if (pendingResultCommandId != null) {
            bridge.queueResult(
                pendingResultCommandId,
                pendingResultAction,
                false,
                "Interrompido por uma tarefa automática."
            );
            pendingResultCommandId = null;
            pendingResultAction = "";
        }
        task = Task.IDLE;
        taskTicks = 0;
        guardPos = null;
        breakPos = null;
        breakExpected = null;
        cancelAutoJob("nova tarefa automática");
        clearNavigation();
        stopActions();
        autoOneShot = true;
        autoTask = next;
        autoPhase = 0;
        autoTicks = 0;
        autoTargetPos = null;
        autoTargetEntityId = -1;
        autoChestLink = null;
        autoPlantingOnly = false;
        autoCooldown = 0;
    }

    private void updateSleepState(MinecraftServer server, ServerPlayer fake) {
        boolean anySleeping = false;
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (player == fake || player.isSpectator()) {
                continue;
            }
            if (player.isSleeping()) {
                anySleeping = true;
                break;
            }
        }
        if (anySleeping && !wasAnyHumanSleeping) {
            sleepAttempted = false;
            if (
                automation.enabled && !automationPaused && automation.sleepWhenPlayerSleeps
                    && fake.isAlive() && !fake.isSleeping()
            ) {
                triggerSleep(fake);
                sleepAttempted = true;
            }
        } else if (!anySleeping && wasAnyHumanSleeping) {
            if (fake.isSleeping()) {
                fake.stopSleeping();
                stat("slept");
                emitEvent("sleep", "Miko acordou junto com você.");
            }
            if (autoTask == AutoTask.SLEEP) {
                stopActions();
                finishAutoJob();
            }
            sleepAttempted = false;
        }
        wasAnyHumanSleeping = anySleeping;
    }

    private void triggerSleep(ServerPlayer fake) {
        ServerLevel level = (ServerLevel) fake.level();
        if (!level.dimensionType().bedWorks()) {
            return;
        }
        cancelAutoJob("dormir");
        clearNavigation();
        stopActions();
        BlockPos bed = findFreeBed(fake);
        if (bed == null) {
            emitEvent("sleep", "Não achei uma cama livre para dormir.");
            return;
        }
        autoTask = AutoTask.SLEEP;
        autoPhase = 0;
        autoTicks = 0;
        autoTargetPos = bed;
        autoOneShot = false;
    }

    private void updateAutomation(MinecraftServer server, ServerPlayer fake, int now) {
        if (autoTask == AutoTask.IDLE) {
            if (!automation.enabled || automationPaused) {
                return;
            }
            if (autoCooldown > 0) {
                autoCooldown--;
                return;
            }
            tryStartAutoJob(fake);
            if (autoTask == AutoTask.IDLE) {
                autoCooldown = 60;
            }
            return;
        }
        if (autoTask == AutoTask.SLEEP) {
            if (!automation.enabled || automationPaused) {
                if (fake.isSleeping()) {
                    fake.stopSleeping();
                }
                stopActions();
                finishAutoJob();
                return;
            }
            if (fake.isSleeping()) {
                return;
            }
            updateAutoSleep(fake, now);
            return;
        }
        if (!automation.enabled && !autoOneShot) {
            stopActions();
            finishAutoJob();
            return;
        }
        if (automationPaused && !autoOneShot) {
            stopActions();
            cancelAutoJob("automação pausada");
            return;
        }
        if (fake.isSleeping()) {
            return;
        }
        autoTicks++;
        switch (autoTask) {
            case CROP -> updateAutoCrop(fake, now);
            case ANIMAL -> updateAutoAnimal(fake, now);
            case CHEST -> updateAutoChest(fake, now);
            case EAT -> updateAutoEat(fake, now);
            default -> finishAutoJob();
        }
        if (autoTask != AutoTask.IDLE && autoTicks > 1600) {
            stopActions();
            emitEvent("automation", "Desisti da tarefa automática (tempo esgotado).");
            finishAutoJob();
        }
    }

    private void tryStartAutoJob(ServerPlayer fake) {
        if (automation.selfCare && fake.getFoodData().getFoodLevel() <= 14) {
            int slot = findInventorySlot(
                fake, stack -> SELF_FOOD_ITEMS.contains(stackPath(stack))
            );
            if (slot >= 0) {
                startAutoJob(AutoTask.EAT);
                return;
            }
        }
        if (automation.autoDefend) {
            LivingEntity enemy = nearestEnemy(fake, 8.0, "");
            if (enemy != null) {
                beginTask(Task.ATTACK);
                targetEntityId = enemy.getId();
                emitEvent("defend", "Defendendo: atacando " + enemy.getName().getString() + ".");
                return;
            }
        }
        if (automation.tendCrops) {
            BlockPos target = findCropTarget(fake, true);
            if (target != null) {
                startAutoJob(AutoTask.CROP);
                autoTargetPos = target;
                autoPlantingOnly = !(fake.level().getBlockState(target).getBlock() instanceof CropBlock);
                return;
            }
        }
        if (automation.feedAnimals) {
            Animal animal = findAnimalTarget(fake);
            if (animal != null) {
                startAutoJob(AutoTask.ANIMAL);
                autoTargetEntityId = animal.getId();
                return;
            }
        }
        if (automation.manageChests && startChestAutoJob(fake)) {
            return;
        }
    }

    // ------------------------------------------------------------ navegação

    private boolean nearBlock(ServerPlayer fake, BlockPos goal, double range) {
        double dx = fake.getX() - (goal.getX() + 0.5);
        double dz = fake.getZ() - (goal.getZ() + 0.5);
        return Math.abs(fake.getY() - goal.getY()) <= 2.5
            && Math.sqrt(dx * dx + dz * dz) <= range;
    }

    private boolean startNavigation(ServerPlayer fake, BlockPos target, double range) {
        if (target == null) {
            return false;
        }
        clearNavigation();
        navGoal = target;
        navRange = range;
        if (nearBlock(fake, target, range)) {
            navPath = new ArrayList<>();
            return true;
        }
        List<BlockPos> path = MikoPathfinder.findPath(
            (ServerLevel) fake.level(),
            fake.blockPosition(),
            target,
            range,
            700
        );
        if (path == null) {
            return false;
        }
        navPath = path;
        navIndex = 0;
        navLastPos = fake.position();
        navLastProgressTick = server == null ? 0 : server.getTickCount();
        return true;
    }

    /** Retorna 0 andando, 1 chegou, -1 falhou/sem caminho. */
    private int tickNavigation(ServerPlayer fake, int now) {
        if (navGoal == null) {
            return -1;
        }
        if (nearBlock(fake, navGoal, navRange)) {
            stopActions();
            return 1;
        }
        if (navPath == null) {
            return -1;
        }
        if (navIndex >= navPath.size()) {
            return -1;
        }
        BlockPos waypoint = navPath.get(navIndex);
        double dx = fake.getX() - (waypoint.getX() + 0.5);
        double dz = fake.getZ() - (waypoint.getZ() + 0.5);
        if (
            Math.sqrt(dx * dx + dz * dz) < 0.8
                && Math.abs(fake.getY() - waypoint.getY()) <= 1.2
        ) {
            navIndex++;
            if (navIndex >= navPath.size()) {
                return nearBlock(fake, navGoal, navRange) ? 1 : -1;
            }
            waypoint = navPath.get(navIndex);
        }
        Vec3 center = MikoPathfinder.center(waypoint);
        lookAt(fake, center, false);
        if (!moving) {
            runPlayer("move forward");
            moving = true;
        }
        if (fake.horizontalCollision && fake.onGround() && now - lastJumpTick > 10) {
            runPlayer("jump once");
            lastJumpTick = now;
        }
        if (navLastPos == null || fake.position().distanceTo(navLastPos) > 0.15) {
            navLastPos = fake.position();
            navLastProgressTick = now;
            navStuckTicks = 0;
        } else if (now - navLastProgressTick > 45) {
            if (navRepaths < 1) {
                navRepaths++;
                BlockPos goal = navGoal;
                double range = navRange;
                clearNavigation();
                return startNavigation(fake, goal, range) ? 0 : -1;
            }
            return -1;
        }
        return 0;
    }

    // ------------------------------------------------------------ plantação

    private static String seedPathForCrop(BlockState state) {
        Block block = state.getBlock();
        if (block == Blocks.WHEAT) {
            return "wheat_seeds";
        }
        if (block == Blocks.CARROTS) {
            return "carrot";
        }
        if (block == Blocks.POTATOES) {
            return "potato";
        }
        if (block == Blocks.BEETROOTS) {
            return "beetroot_seeds";
        }
        return "";
    }

    private static String cropName(BlockState state) {
        Block block = state.getBlock();
        if (block == Blocks.WHEAT) {
            return "trigo";
        }
        if (block == Blocks.CARROTS) {
            return "cenoura";
        }
        if (block == Blocks.POTATOES) {
            return "batata";
        }
        if (block == Blocks.BEETROOTS) {
            return "beterraba";
        }
        return "planta";
    }

    private static String seedName(String seedPath) {
        return switch (seedPath) {
            case "wheat_seeds" -> "sementes de trigo";
            case "beetroot_seeds" -> "sementes de beterraba";
            case "carrot" -> "cenoura";
            case "potato" -> "batata";
            default -> seedPath.replace('_', ' ');
        };
    }

    private static BlockState cropStateForSeed(String seedPath) {
        return switch (seedPath) {
            case "wheat_seeds" -> Blocks.WHEAT.defaultBlockState();
            case "beetroot_seeds" -> Blocks.BEETROOTS.defaultBlockState();
            case "carrot" -> Blocks.CARROTS.defaultBlockState();
            case "potato" -> Blocks.POTATOES.defaultBlockState();
            default -> Blocks.AIR.defaultBlockState();
        };
    }

    private BlockPos findCropTarget(ServerPlayer fake, boolean includeFarmland) {
        ServerLevel level = (ServerLevel) fake.level();
        BlockPos base = baseCenter(fake);
        int radius = (int) Math.round(automation.radius);
        boolean hasSeeds = findInventorySlot(fake, stack -> SEED_ITEMS.contains(stackPath(stack))) >= 0;
        BlockPos bestMature = null;
        double bestMatureDist = Double.MAX_VALUE;
        BlockPos bestFarm = null;
        double bestFarmDist = Double.MAX_VALUE;
        int minY = base.getY() - 4;
        int maxY = base.getY() + 8;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                if (dx * dx + dz * dz > radius * radius) {
                    continue;
                }
                int x = base.getX() + dx;
                int z = base.getZ() + dz;
                for (int y = minY; y <= maxY; y++) {
                    BlockPos pos = new BlockPos(x, y, z);
                    if (!level.isLoaded(pos)) {
                        continue;
                    }
                    BlockState state = level.getBlockState(pos);
                    if (state.getBlock() instanceof CropBlock crop && crop.isMaxAge(state)) {
                        double dist = fake.distanceToSqr(x + 0.5, y + 0.5, z + 0.5);
                        if (dist < bestMatureDist) {
                            bestMatureDist = dist;
                            bestMature = pos;
                        }
                    } else if (
                        includeFarmland && hasSeeds && state.getBlock() instanceof FarmBlock
                            && level.getBlockState(pos.above()).isAir()
                    ) {
                        double dist = fake.distanceToSqr(x + 0.5, y + 0.5, z + 0.5);
                        if (dist < bestFarmDist) {
                            bestFarmDist = dist;
                            bestFarm = pos.above();
                        }
                    }
                }
            }
        }
        return bestMature != null ? bestMature : bestFarm;
    }

    private void updateAutoCrop(ServerPlayer fake, int now) {
        if (autoTargetPos == null) {
            finishAutoJob();
            return;
        }
        if (autoPhase == 0) {
            if (startNavigation(fake, autoTargetPos, 2.6)) {
                autoPhase = 1;
            } else {
                emitEvent("automation", "Não consegui achar um caminho até a plantação.");
                stopActions();
                finishAutoJob();
            }
            return;
        }
        if (autoPhase == 1) {
            int nav = tickNavigation(fake, now);
            if (nav == 0) {
                return;
            }
            if (nav < 0) {
                emitEvent("automation", "Fiquei presa no caminho até a plantação.");
                stopActions();
                finishAutoJob();
                return;
            }
            stopActions();
            clearNavigation();
            autoPhase = 2;
            return;
        }
        ServerLevel level = (ServerLevel) fake.level();
        BlockPos pos = autoTargetPos;
        BlockState state = level.getBlockState(pos);
        if (state.getBlock() instanceof CropBlock crop && crop.isMaxAge(state)) {
            List<ItemStack> drops = Block.getDrops(
                state,
                level,
                pos,
                null,
                fake,
                fake.getMainHandItem()
            );
            level.destroyBlock(pos, false);
            giveDrops(fake, level, pos, drops);
            String seed = seedPathForCrop(state);
            boolean replanted = false;
            if (!seed.isEmpty() && consumeOne(fake, seed)) {
                level.setBlock(pos, cropStateForSeed(seed), 3);
                replanted = true;
            }
            stat("crops");
            if (replanted) {
                stat("planted");
            }
            emitEvent(
                "automation",
                "Colhi " + cropName(state)
                    + (replanted ? " e replantei." : " (sem sementes para replantar).")
            );
        } else if (
            state.getBlock() instanceof FarmBlock && level.getBlockState(pos.above()).isAir()
        ) {
            int slot = findInventorySlot(
                fake, stack -> SEED_ITEMS.contains(stackPath(stack))
            );
            if (slot >= 0) {
                String seed = stackPath(fake.getInventory().getItem(slot));
                BlockState planted = cropStateForSeed(seed);
                if (!planted.isAir() && consumeOne(fake, seed)) {
                    level.setBlock(pos.above(), planted, 3);
                    stat("planted");
                    emitEvent("automation", "Plantei " + seedName(seed) + " na fazenda.");
                }
            }
        }
        stopActions();
        finishAutoJob();
    }

    // -------------------------------------------------------------- animais

    private Animal findAnimalTarget(ServerPlayer fake) {
        ServerLevel level = (ServerLevel) fake.level();
        BlockPos base = baseCenter(fake);
        double radius = automation.radius;
        AABB area = new AABB(
            base.getX() - radius - 2.0,
            base.getY() - 4.0,
            base.getZ() - radius - 2.0,
            base.getX() + radius + 2.0,
            base.getY() + 8.0,
            base.getZ() + radius + 2.0
        );
        List<Animal> animals = level.getEntitiesOfClass(
            Animal.class,
            area,
            animal -> {
                if (
                    !animal.isAlive() || animal.isBaby() || animal.isInLove()
                        || !animal.canBreed() || animal.hasCustomName()
                ) {
                    return false;
                }
                if (animal instanceof TamableAnimal tame && tame.isTame()) {
                    return false;
                }
                if (
                    animal.distanceToSqr(
                        base.getX() + 0.5,
                        base.getY() + 0.5,
                        base.getZ() + 0.5
                    ) > radius * radius
                ) {
                    return false;
                }
                return findInventorySlot(fake, animal::isFood) >= 0;
            }
        );
        return animals.stream()
            .min(Comparator.comparingDouble(animal -> animal.distanceToSqr(fake)))
            .orElse(null);
    }

    private void updateAutoAnimal(ServerPlayer fake, int now) {
        Entity entity = autoTargetEntityId >= 0
            ? ((ServerLevel) fake.level()).getEntity(autoTargetEntityId)
            : null;
        if (
            !(entity instanceof Animal animal) || !animal.isAlive()
                || animal.isInLove() || animal.isBaby()
        ) {
            stopActions();
            finishAutoJob();
            return;
        }
        if (autoPhase == 0) {
            if (startNavigation(fake, animal.blockPosition(), 2.8)) {
                autoPhase = 1;
            } else {
                emitEvent("automation", "Não consegui achar um caminho até o animal.");
                stopActions();
                finishAutoJob();
            }
            return;
        }
        if (autoPhase == 1) {
            if (navGoal != null && animal.blockPosition().distSqr(navGoal) > 9) {
                clearNavigation();
                autoPhase = 0;
                return;
            }
            int nav = tickNavigation(fake, now);
            if (nav == 0) {
                return;
            }
            if (nav < 0) {
                emitEvent("automation", "Não consegui chegar até o animal.");
                stopActions();
                finishAutoJob();
                return;
            }
            stopActions();
            clearNavigation();
            autoPhase = 2;
            return;
        }
        if (fake.distanceTo(animal) > 4.5) {
            clearNavigation();
            autoPhase = 0;
            return;
        }
        int slot = findInventorySlot(fake, animal::isFood);
        if (slot < 0) {
            emitEvent("automation", "Acabou a comida para animais.");
            stopActions();
            finishAutoJob();
            return;
        }
        prepareHotbarSlot(fake, slot);
        ItemStack food = fake.getMainHandItem().copy();
        InteractionResult result = animal.mobInteract(fake, InteractionHand.MAIN_HAND);
        if (
            result.consumesAction() || animal.isInLove() || animal.getInLoveTime() > 0
        ) {
            stat("animals");
            emitEvent(
                "automation",
                "Alimentei " + animal.getName().getString() + " com " + itemName(food) + "."
            );
        }
        stopActions();
        finishAutoJob();
    }

    // ----------------------------------------------------------------- baús

    private static Container containerAt(ServerLevel level, BlockPos pos) {
        if (!level.isLoaded(pos)) {
            return null;
        }
        BlockState state = level.getBlockState(pos);
        if (state.getBlock() instanceof ChestBlock chest) {
            return ChestBlock.getContainer(chest, state, level, pos, false);
        }
        if (state.getBlock() instanceof BarrelBlock) {
            return level.getBlockEntity(pos) instanceof Container container ? container : null;
        }
        return null;
    }

    private boolean hasDepositSurplus(ServerPlayer fake) {
        for (String path : DEPOSIT_ITEMS) {
            if (countItem(fake, path) > RESERVE_COUNTS.getOrDefault(path, 0)) {
                return true;
            }
        }
        return false;
    }

    private boolean needsWithdrawal(ServerPlayer fake) {
        return countItems(fake, SEED_ITEMS) < 8 || countItems(fake, ANIMAL_FOOD_ITEMS) < 4;
    }

    private static boolean hasChestSpace(Container container) {
        for (int slot = 0; slot < container.getContainerSize(); slot++) {
            ItemStack stack = container.getItem(slot);
            if (stack.isEmpty() || stack.getCount() < stack.getMaxStackSize()) {
                return true;
            }
        }
        return false;
    }

    private boolean chestHasNeeded(Container container, ServerPlayer fake) {
        int seeds = countItems(fake, SEED_ITEMS);
        int animalFood = countItems(fake, ANIMAL_FOOD_ITEMS);
        for (int slot = 0; slot < container.getContainerSize(); slot++) {
            ItemStack stack = container.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            String path = stackPath(stack);
            if (seeds < 8 && SEED_ITEMS.contains(path)) {
                return true;
            }
            if (animalFood < 4 && ANIMAL_FOOD_ITEMS.contains(path)) {
                return true;
            }
        }
        return false;
    }

    private boolean startChestAutoJob(ServerPlayer fake) {
        ServerLevel level = (ServerLevel) fake.level();
        String dimension = dimensionOf(fake);
        List<MikoAutomationConfig.ChestLink> links = automation.chestsIn(dimension);
        if (links.isEmpty()) {
            return false;
        }
        boolean canDeposit = hasDepositSurplus(fake);
        boolean canWithdraw = needsWithdrawal(fake);
        if (!canDeposit && !canWithdraw) {
            return false;
        }
        for (MikoAutomationConfig.ChestLink link : links) {
            BlockPos pos = new BlockPos(link.x, link.y, link.z);
            Container container = containerAt(level, pos);
            if (container == null) {
                continue;
            }
            if (link.mode.equals("deposit") && canDeposit && hasChestSpace(container)) {
                autoTask = AutoTask.CHEST;
                autoPhase = 0;
                autoTicks = 0;
                autoChestLink = link;
                autoTargetPos = pos;
                clearNavigation();
                return true;
            }
            if (link.mode.equals("source") && canWithdraw && chestHasNeeded(container, fake)) {
                autoTask = AutoTask.CHEST;
                autoPhase = 0;
                autoTicks = 0;
                autoChestLink = link;
                autoTargetPos = pos;
                clearNavigation();
                return true;
            }
        }
        return false;
    }

    private void updateAutoChest(ServerPlayer fake, int now) {
        if (autoChestLink == null || autoTargetPos == null) {
            finishAutoJob();
            return;
        }
        if (autoPhase == 0) {
            if (startNavigation(fake, autoTargetPos, 3.0)) {
                autoPhase = 1;
            } else {
                emitEvent("automation", "Não consegui achar um caminho até o baú.");
                stopActions();
                finishAutoJob();
            }
            return;
        }
        if (autoPhase == 1) {
            int nav = tickNavigation(fake, now);
            if (nav == 0) {
                return;
            }
            if (nav < 0) {
                emitEvent("automation", "Não consegui chegar até o baú.");
                stopActions();
                finishAutoJob();
                return;
            }
            stopActions();
            clearNavigation();
            autoPhase = 2;
            return;
        }
        ServerLevel level = (ServerLevel) fake.level();
        Container container = containerAt(level, autoTargetPos);
        if (container == null) {
            emitEvent("automation", "O baú vinculado não existe mais ou foi movido.");
            stopActions();
            finishAutoJob();
            return;
        }
        if (autoChestLink.mode.equals("deposit")) {
            int moved = depositSurplus(fake, container);
            if (moved > 0) {
                stat("deposited", moved);
                markContainer(container);
                emitEvent("automation", "Guardei " + moved + " item(ns) no baú.");
            }
        } else {
            int moved = withdrawNeeded(fake, container);
            if (moved > 0) {
                stat("withdrawn", moved);
                markContainer(container);
                emitEvent("automation", "Peguei " + moved + " item(ns) do baú.");
            }
        }
        stopActions();
        finishAutoJob();
    }

    private static void markContainer(Container container) {
        try {
            container.setChanged();
        } catch (RuntimeException ignored) {
            // container de outro mod pode não implementar setChanged
        }
    }

    private int depositSurplus(ServerPlayer fake, Container container) {
        int movedTotal = 0;
        Inventory inventory = fake.getInventory();
        int limit = Math.min(36, inventory.getContainerSize());
        boolean chestFull = false;
        for (String path : DEPOSIT_ITEMS) {
            int surplus = countItem(fake, path) - RESERVE_COUNTS.getOrDefault(path, 0);
            if (surplus <= 0) {
                continue;
            }
            for (int slot = 0; slot < limit && surplus > 0 && !chestFull; slot++) {
                ItemStack stack = inventory.getItem(slot);
                if (stack.isEmpty() || !stackPath(stack).equals(path)) {
                    continue;
                }
                int move = Math.min(surplus, stack.getCount());
                ItemStack toMove = stack.copy();
                toMove.setCount(move);
                int inserted = insertIntoContainer(container, toMove);
                if (inserted > 0) {
                    stack.shrink(inserted);
                    if (stack.isEmpty()) {
                        inventory.setItem(slot, ItemStack.EMPTY);
                    }
                    surplus -= inserted;
                    movedTotal += inserted;
                }
                if (inserted < move) {
                    chestFull = true;
                }
            }
            if (chestFull) {
                break;
            }
        }
        inventory.setChanged();
        return movedTotal;
    }

    private static int insertIntoContainer(Container container, ItemStack stack) {
        int remaining = stack.getCount();
        for (int slot = 0; slot < container.getContainerSize() && remaining > 0; slot++) {
            ItemStack current = container.getItem(slot);
            if (
                !current.isEmpty() && ItemStack.isSameItemSameComponents(current, stack)
                    && current.getCount() < current.getMaxStackSize()
            ) {
                int add = Math.min(remaining, current.getMaxStackSize() - current.getCount());
                current.grow(add);
                container.setItem(slot, current);
                remaining -= add;
            }
        }
        for (int slot = 0; slot < container.getContainerSize() && remaining > 0; slot++) {
            if (container.getItem(slot).isEmpty()) {
                int add = Math.min(remaining, stack.getMaxStackSize());
                ItemStack copy = stack.copy();
                copy.setCount(add);
                container.setItem(slot, copy);
                remaining -= add;
            }
        }
        return stack.getCount() - remaining;
    }

    private int withdrawNeeded(ServerPlayer fake, Container container) {
        int needSeeds = Math.max(0, 8 - countItems(fake, SEED_ITEMS));
        int needFood = Math.max(0, 4 - countItems(fake, ANIMAL_FOOD_ITEMS));
        if (needSeeds <= 0 && needFood <= 0) {
            return 0;
        }
        int movedTotal = 0;
        for (int slot = 0; slot < container.getContainerSize(); slot++) {
            if (needSeeds <= 0 && needFood <= 0) {
                break;
            }
            ItemStack stack = container.getItem(slot);
            if (stack.isEmpty()) {
                continue;
            }
            String path = stackPath(stack);
            int take = 0;
            if (needSeeds > 0 && SEED_ITEMS.contains(path)) {
                take = Math.min(needSeeds, stack.getCount());
            } else if (needFood > 0 && ANIMAL_FOOD_ITEMS.contains(path)) {
                take = Math.min(needFood, stack.getCount());
            }
            if (take <= 0) {
                continue;
            }
            ItemStack removed = container.removeItem(slot, take);
            if (removed.isEmpty()) {
                continue;
            }
            int added = addToInventory(fake, removed.copy());
            if (added > 0) {
                movedTotal += added;
                if (SEED_ITEMS.contains(path)) {
                    needSeeds = Math.max(0, needSeeds - added);
                }
                if (ANIMAL_FOOD_ITEMS.contains(path)) {
                    needFood = Math.max(0, needFood - added);
                }
            }
            if (added < removed.getCount()) {
                ItemStack leftover = removed.copy();
                leftover.setCount(removed.getCount() - added);
                Block.popResource((ServerLevel) fake.level(), fake.blockPosition(), leftover);
            }
        }
        fake.getInventory().setChanged();
        return movedTotal;
    }

    // ------------------------------------------------------------------ sono

    private boolean bedOccupied(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        if (!(state.getBlock() instanceof BedBlock)) {
            return true;
        }
        if (state.getValue(BedBlock.OCCUPIED)) {
            return true;
        }
        List<LivingEntity> sleepers = level.getEntitiesOfClass(
            LivingEntity.class,
            new AABB(pos).inflate(1.0),
            LivingEntity::isSleeping
        );
        return !sleepers.isEmpty();
    }

    private boolean isFreeBedAt(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        if (!(state.getBlock() instanceof BedBlock)) {
            return false;
        }
        Direction facing = state.getValue(HorizontalDirectionalBlock.FACING);
        BlockPos other = state.getValue(BedBlock.PART) == BedPart.FOOT
            ? pos.relative(facing)
            : pos.relative(facing.getOpposite());
        return !bedOccupied(level, pos) && !bedOccupied(level, other);
    }

    private BlockPos findFreeBed(ServerPlayer fake) {
        ServerLevel level = (ServerLevel) fake.level();
        BlockPos base = baseCenter(fake);
        int radius = (int) Math.round(Math.min(automation.radius, 32.0));
        BlockPos best = null;
        double bestDist = Double.MAX_VALUE;
        int minY = base.getY() - 4;
        int maxY = base.getY() + 6;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                if (dx * dx + dz * dz > radius * radius) {
                    continue;
                }
                for (int y = minY; y <= maxY; y++) {
                    BlockPos pos = new BlockPos(base.getX() + dx, y, base.getZ() + dz);
                    if (!level.isLoaded(pos) || !(level.getBlockState(pos).getBlock() instanceof BedBlock)) {
                        continue;
                    }
                    if (!isFreeBedAt(level, pos)) {
                        continue;
                    }
                    double dist = fake.distanceToSqr(
                        pos.getX() + 0.5,
                        pos.getY() + 0.5,
                        pos.getZ() + 0.5
                    );
                    if (dist < bestDist) {
                        bestDist = dist;
                        best = pos;
                    }
                }
            }
        }
        return best;
    }

    private void updateAutoSleep(ServerPlayer fake, int now) {
        if (autoTargetPos == null) {
            finishAutoJob();
            return;
        }
        if (autoPhase == 0) {
            if (startNavigation(fake, autoTargetPos, 2.3)) {
                autoPhase = 1;
            } else {
                emitEvent("sleep", "Não consegui achar um caminho até a cama.");
                stopActions();
                finishAutoJob();
            }
            return;
        }
        if (autoPhase == 1) {
            int nav = tickNavigation(fake, now);
            if (nav == 0) {
                return;
            }
            if (nav < 0) {
                emitEvent("sleep", "Não consegui chegar até a cama.");
                stopActions();
                finishAutoJob();
                return;
            }
            stopActions();
            clearNavigation();
            autoPhase = 2;
            return;
        }
        ServerLevel level = (ServerLevel) fake.level();
        if (!isFreeBedAt(level, autoTargetPos)) {
            BlockPos other = findFreeBed(fake);
            if (other != null) {
                autoTargetPos = other;
                autoPhase = 0;
                clearNavigation();
                return;
            }
            emitEvent("sleep", "A cama ficou ocupada.");
            stopActions();
            finishAutoJob();
            return;
        }
        var result = fake.startSleepInBed(autoTargetPos);
        if (result.left().isEmpty()) {
            stat("slept");
            autoPhase = 3;
        } else {
            emitEvent("sleep", "Não consegui dormir nessa cama.");
            stopActions();
            finishAutoJob();
        }
    }

    // ------------------------------------------------------------- auto-cuidado

    private void updateAutoEat(ServerPlayer fake, int now) {
        if (autoPhase == 0) {
            int slot = findInventorySlot(
                fake, stack -> SELF_FOOD_ITEMS.contains(stackPath(stack))
            );
            if (slot < 0) {
                finishAutoJob();
                return;
            }
            prepareHotbarSlot(fake, slot);
            runPlayer("use continuous");
            using = true;
            autoPhase = 1;
            autoTicks = 0;
            return;
        }
        if (autoPhase == 1) {
            if (autoTicks < 45) {
                return;
            }
            stopActions();
            stat("meals");
            emitEvent("automation", "Comi para recuperar a fome.");
            finishAutoJob();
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
        if (server != null) {
            for (ServerPlayer player : server.getPlayerList().getPlayers()) {
                if (ServerPlayNetworking.canSend(player, MikoSayPayload.TYPE)) {
                    ServerPlayNetworking.send(player, new MikoSayPayload(text));
                }
            }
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
        JsonObject auto = new JsonObject();
        auto.addProperty("enabled", automation.enabled);
        auto.addProperty("paused", automationPaused);
        auto.addProperty("task", autoTask.name().toLowerCase(Locale.ROOT));
        auto.addProperty("one_shot", autoOneShot);
        auto.addProperty("radius", automation.radius);
        auto.addProperty("base_set", automation.hasBase());
        auto.addProperty("chests", automation.chestsIn(
            fake != null ? dimensionOf(fake) : automation.baseDimension
        ).size());
        auto.addProperty("humans_sleeping", wasAnyHumanSleeping);
        JsonObject stats = new JsonObject();
        for (Map.Entry<String, Integer> entry : autoStats.entrySet()) {
            stats.addProperty(entry.getKey(), entry.getValue());
        }
        auto.add("stats", stats);
        root.add("automation", auto);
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
