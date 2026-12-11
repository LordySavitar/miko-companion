from app.audio import SentenceBuffer, clean_for_speech, split_sentences


def test_split_sentences_basic():
    text = "Oi! Tudo bem? Eu sou a Miko. Vamos conversar"
    assert split_sentences(text) == [
        "Oi!",
        "Tudo bem?",
        "Eu sou a Miko.",
        "Vamos conversar",
    ]


def test_sentence_buffer_streams_ready_sentences():
    buffer = SentenceBuffer(min_len=4)
    tokens = ["Olá", ", ", "tudo ", "bem", "?", " Eu ", "sou ", "a ", "Miko", "."]
    ready = []
    for token in tokens:
        ready.extend(buffer.feed(token))
    assert ready == ["Olá, tudo bem?", "Eu sou a Miko."]
    assert buffer.flush() is None


def test_sentence_buffer_flushes_tail():
    buffer = SentenceBuffer(min_len=4)
    assert buffer.feed("sem ponto final") == []
    assert buffer.flush() == "sem ponto final"


def test_clean_for_speech_removes_markdown_actions_and_emoji():
    raw = "**Oi!** *sorri* (inclina a cabeça) Tudo bem? 😊"
    cleaned = clean_for_speech(raw)
    assert "*" not in cleaned
    assert "(" not in cleaned
    assert "😊" not in cleaned
    assert "Oi!" in cleaned and "Tudo bem?" in cleaned
