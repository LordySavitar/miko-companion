from app.emotion import EMOTIONS, detect_emotion


def test_detect_emotion_ptbr_markers():
    assert detect_emotion("Que bom, parabéns!") == "happy"
    assert detect_emotion("Sinto muito, que pena.") == "sad"
    assert detect_emotion("Uau, sério?!") == "surprised"
    assert detect_emotion("Que absurdo, isso me dá raiva.") == "angry"
    assert detect_emotion("Deixa eu ver... hmm.") == "thinking"
    assert detect_emotion("Boa noite, descanse bem.") == "relaxed"
    assert detect_emotion("Hoje é segunda-feira.") == "neutral"
    assert detect_emotion("") == "neutral"


def test_detect_emotion_uses_parenthetical_action_first():
    assert detect_emotion("(sorri) Tudo bem.") == "happy"
    assert detect_emotion("(suspira) Vamos ver.") == "sad"
    assert detect_emotion("(olhos arregalados) Oi.") == "surprised"
    assert detect_emotion("(pensa) Hmm.") == "thinking"


def test_detect_emotion_always_returns_known_value():
    for text in ("", "...", "123", "!!", "😊"):
        assert detect_emotion(text) in EMOTIONS
