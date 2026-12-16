"""Jogo de teste do Modo Gaming (fake player da Miko em uma mina)."""

from __future__ import annotations

import copy
from typing import Any

from .protocol import clean_text

FAKE_ACTIONS: list[dict[str, str]] = [
    {"id": "say", "risk": "none", "description": "Falar no chat do jogo."},
    {"id": "follow_player", "risk": "low", "description": "Seguir o jogador."},
    {"id": "come_here", "risk": "low", "description": "Vir até o jogador."},
    {"id": "stop", "risk": "low", "description": "Parar o que estiver fazendo."},
    {"id": "guard_area", "risk": "low", "description": "Guardar a área atual."},
    {
        "id": "collect_nearby_items",
        "risk": "low",
        "description": "Recolher itens soltos por perto.",
    },
    {
        "id": "attack_hostile",
        "risk": "low",
        "description": "Atacar o mob hostil mais próximo.",
    },
    {"id": "use_item", "risk": "low", "description": "Usar um item do inventário."},
    {"id": "place_block", "risk": "high", "description": "Colocar um bloco no mundo."},
    {"id": "break_block", "risk": "high", "description": "Quebrar um bloco próximo."},
]


class FakeGame:
    """Simulador em memória: sem rede, sem jogo real, mesmas regras de ação."""

    title = "Mina de Teste (fake)"
    adapter = "fake"

    def __init__(self) -> None:
        self.following = True
        self.guarding = False
        self.hp = 18
        self.max_hp = 20
        self.food = 14
        self.inventory: dict[str, int] = {"maçã": 3, "tocha": 8}
        self.hostiles: list[dict[str, Any]] = [
            {"id": "zumbi-1", "name": "Zumbi", "distance": 4.2}
        ]
        self.ground_items: list[dict[str, Any]] = [{"name": "osso", "count": 1}]
        self.chat: list[str] = ["Miko entrou no jogo."]
        self.position = {"x": 12, "y": 64, "z": -4}

    def state_snapshot(self) -> dict[str, Any]:
        inventory = [
            {"name": name, "count": count}
            for name, count in self.inventory.items()
            if count > 0
        ]
        return {
            "self": {
                "name": "Miko",
                "hp": self.hp,
                "max_hp": self.max_hp,
                "food": self.food,
                "following": self.following,
                "guarding": self.guarding,
                "position": dict(self.position),
            },
            "inventory": inventory,
            "nearby": {
                "hostiles": copy.deepcopy(self.hostiles),
                "items": copy.deepcopy(self.ground_items),
            },
            "chat": self.chat[-6:],
        }

    def _add_item(self, item: str, count: int = 1) -> None:
        self.inventory[item] = self.inventory.get(item, 0) + count

    def _take_item(self, item: str) -> bool:
        if self.inventory.get(item, 0) <= 0:
            return False
        self.inventory[item] -= 1
        if self.inventory[item] <= 0:
            self.inventory.pop(item, None)
        return True

    def execute(self, action: str, params: dict[str, Any]) -> tuple[bool, str]:
        if action == "say":
            text = clean_text(params.get("text") or "", 250)
            if not text:
                return False, "Escreva o que a Miko deve falar."
            self.chat.append(f"Miko: {text}")
            return True, f"Miko disse no jogo: “{text}”."
        if action == "follow_player":
            self.following = True
            self.guarding = False
            return True, "Miko agora está seguindo o jogador."
        if action == "come_here":
            self.following = True
            self.guarding = False
            return True, "Miko está vindo até você."
        if action == "stop":
            self.following = False
            self.guarding = False
            return True, "Miko parou e ficou esperando."
        if action == "guard_area":
            self.following = False
            self.guarding = True
            return True, "Miko está guardando a área."
        if action == "collect_nearby_items":
            if not self.ground_items:
                return True, "Não há itens soltos por perto."
            picked: list[str] = []
            for item in self.ground_items:
                name = str(item.get("name") or "item")
                count = max(1, int(item.get("count") or 1))
                self._add_item(name, count)
                picked.append(f"{name} x{count}")
            self.ground_items.clear()
            return True, "Miko recolheu: " + ", ".join(picked) + "."
        if action == "attack_hostile":
            if not self.hostiles:
                return True, "Não há mobs hostis por perto."
            target = self.hostiles.pop(0)
            return True, f"Miko atacou {target.get('name') or 'o mob hostil'}."
        if action == "use_item":
            item = clean_text(params.get("item") or "", 60).lower()
            if not item:
                return False, "Informe o item que a Miko deve usar."
            if not self._take_item(item):
                return False, f"Miko não tem “{item}” no inventário."
            if item == "maçã":
                self.food = min(20, self.food + 4)
                self.hp = min(self.max_hp, self.hp + 1)
                return True, "Miko comeu uma maçã e recuperou fome/vida."
            return True, f"Miko usou {item}."
        if action == "place_block":
            block = clean_text(params.get("block") or "tocha", 40).lower()
            if not self._take_item(block):
                return False, f"Miko não tem “{block}” no inventário."
            return True, f"Miko colocou {block}."
        if action == "break_block":
            block = clean_text(params.get("block") or "bloco", 40)
            return True, f"Miko quebrou {block}."
        return False, f"Ação “{action}” não suportada pelo jogo fake."
