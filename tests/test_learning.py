import tempfile
from pathlib import Path

from app.learning import Learning


def test_capture_preferences_and_style(tmp_path):
    learning = Learning(tmp_path / "learning.db")

    items = learning.capture(
        "Oi! Eu gosto muito de café, mas prefiro que você fale mais devagar."
    )
    contents = {item["content"] for item in items}
    assert any("café" in content for content in contents)
    assert any("devagar" in content for content in contents)

    learning.capture("Não gosto de barulho alto.")
    learning.capture("Me chama de Mi.")
    assert any("Não gosta de barulho" in item for item in learning.recall("barulho"))
    assert any(item["content"].endswith("Mi") for item in learning.all(kind="name"))


def test_add_is_idempotent_and_trim():
    learning = Learning(Path(tempfile.mkdtemp()) / "learning.db")
    assert learning.add("Gosta de pizza", kind="preference", max_items=3)
    assert learning.add("Gosta de pizza", kind="preference", max_items=3) is None
    for index in range(4):
        learning.add(f"Prefere o tom {index}", kind="style", max_items=3)
    assert learning.stats()["total"] == 3


def test_forget_and_wipe(tmp_path):
    learning = Learning(tmp_path / "learning.db")
    learning.add("Gosta de café", kind="preference")
    learning.add("Prefere respostas curtas", kind="style")
    assert learning.forget("café") == 1
    assert learning.stats()["total"] == 1
    learning.wipe()
    assert learning.stats()["total"] == 0


def test_prompt_block_mentions_preferences(tmp_path):
    learning = Learning(tmp_path / "learning.db")
    learning.add("Gosta de conversas calmas", kind="preference")
    block = learning.prompt_block()
    assert "conversas calmas" in block
    assert "Aprendizados" in block
