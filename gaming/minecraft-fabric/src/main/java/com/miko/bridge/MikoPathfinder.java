package com.miko.bridge;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;
import java.util.Set;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.Vec3;

/** A* simples (grade de pés, sobe/desce 1 bloco, evita perigos) para o fake player. */
public final class MikoPathfinder {
    private static final Set<String> HAZARDS = Set.of(
        "lava",
        "fire",
        "soul_fire",
        "magma_block",
        "cactus",
        "sweet_berry_bush",
        "powder_snow",
        "campfire",
        "soul_campfire",
        "wither_rose"
    );
    private static final Direction[] DIRECTIONS = {
        Direction.NORTH,
        Direction.SOUTH,
        Direction.EAST,
        Direction.WEST
    };

    private MikoPathfinder() {}

    private static final class Node {
        final BlockPos pos;
        final double g;
        final double f;
        final Node parent;

        Node(BlockPos pos, double g, double f, Node parent) {
            this.pos = pos;
            this.g = g;
            this.f = f;
            this.parent = parent;
        }
    }

    public static List<BlockPos> findPath(
        ServerLevel level,
        BlockPos start,
        BlockPos goal,
        double range,
        int maxNodes
    ) {
        if (start == null || goal == null) {
            return null;
        }
        if (within(start, goal, range)) {
            return new ArrayList<>();
        }
        PriorityQueue<Node> open = new PriorityQueue<>(Comparator.comparingDouble(node -> node.f));
        Map<BlockPos, Double> best = new HashMap<>();
        Set<BlockPos> closed = new HashSet<>();
        open.add(new Node(start, 0.0, heuristic(start, goal), null));
        best.put(start, 0.0);
        int expanded = 0;
        while (!open.isEmpty() && expanded < Math.max(50, maxNodes)) {
            Node current = open.poll();
            if (!closed.add(current.pos)) {
                continue;
            }
            expanded++;
            if (within(current.pos, goal, range)) {
                return buildPath(current);
            }
            for (Direction direction : DIRECTIONS) {
                BlockPos horizontal = current.pos.relative(direction);
                double stepCost = 1.0;
                BlockPos next = null;
                if (walkable(level, horizontal)) {
                    next = horizontal;
                } else if (walkable(level, horizontal.above())) {
                    next = horizontal.above();
                    stepCost = 1.5;
                } else if (walkable(level, horizontal.below())) {
                    next = horizontal.below();
                    stepCost = 1.2;
                }
                if (next == null || closed.contains(next)) {
                    continue;
                }
                double tentative = current.g + stepCost;
                Double previous = best.get(next);
                if (previous != null && previous <= tentative) {
                    continue;
                }
                best.put(next, tentative);
                open.add(new Node(next, tentative, tentative + heuristic(next, goal), current));
            }
        }
        return null;
    }

    private static List<BlockPos> buildPath(Node node) {
        List<BlockPos> path = new ArrayList<>();
        Node current = node;
        while (current != null && current.parent != null) {
            path.add(current.pos);
            current = current.parent;
        }
        Collections.reverse(path);
        return path;
    }

    private static double heuristic(BlockPos pos, BlockPos goal) {
        double dx = (pos.getX() + 0.5) - (goal.getX() + 0.5);
        double dz = (pos.getZ() + 0.5) - (goal.getZ() + 0.5);
        return Math.sqrt(dx * dx + dz * dz) + Math.abs(pos.getY() - goal.getY()) * 0.5;
    }

    public static boolean within(BlockPos pos, BlockPos goal, double range) {
        double dx = (pos.getX() + 0.5) - (goal.getX() + 0.5);
        double dz = (pos.getZ() + 0.5) - (goal.getZ() + 0.5);
        return Math.abs(pos.getY() - goal.getY()) <= 2
            && Math.sqrt(dx * dx + dz * dz) <= range;
    }

    private static boolean walkable(ServerLevel level, BlockPos feet) {
        if (!level.isLoaded(feet)) {
            return false;
        }
        BlockState below = level.getBlockState(feet.below());
        if (below.getCollisionShape(level, feet.below()).isEmpty()) {
            return false;
        }
        if (isHazard(level, feet.below())) {
            return false;
        }
        BlockState state = level.getBlockState(feet);
        BlockState head = level.getBlockState(feet.above());
        if (isHazard(level, feet)) {
            return false;
        }
        return state.getCollisionShape(level, feet).isEmpty()
            && head.getCollisionShape(level, feet.above()).isEmpty()
            && state.getFluidState().isEmpty()
            && head.getFluidState().isEmpty();
    }

    private static boolean isHazard(ServerLevel level, BlockPos pos) {
        BlockState state = level.getBlockState(pos);
        String path = BuiltInRegistries.BLOCK.getKey(state.getBlock()).getPath();
        return HAZARDS.contains(path);
    }

    public static Vec3 center(BlockPos pos) {
        return new Vec3(pos.getX() + 0.5, pos.getY() + 0.5, pos.getZ() + 0.5);
    }
}
