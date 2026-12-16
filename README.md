# Miko — companheira de IA leve

[![CI](https://github.com/LordySavitar/miko-companion/actions/workflows/ci.yml/badge.svg)](https://github.com/LordySavitar/miko-companion/actions/workflows/ci.yml)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Offline-first](https://img.shields.io/badge/offline--first-sim-4ade80.svg)](README.md#base-local-5-gb)

Uma companheira virtual no estilo do [OpenAmika](https://github.com/zeekk0/OpenAmika), mas pensada
para rodar em PCs modestos: **CPU de 4 núcleos, 8 GB de RAM, sem GPU e sem PyTorch**.

| | OpenAmika | Miko |
|---|---|---|
| Disco | ~37 GB | **< 1 GB** |
| Instalação | 30–60 min, ~16 GB de download | **2–5 min** || GPU | NVIDIA RTX 20xx+, 8 GB VRAM | **nenhuma** |
| Processos | 5–6 (5 ambientes Python) | **1** |
| STT | SenseVoice + torch | Web Speech API (navegador) ou faster-whisper (opcional) |
| TTS | GPT-SoVITS + torch | edge-tts (grátis), SAPI (Windows), Piper ou Kokoro (offline) |
| Memória | bge-m3 + torch | SQLite FTS5 + fatos extraídos pelo LLM |
| Cérebro | 3 modelos + 4 papéis | 1 modelo, streaming (nuvem ou Ollama) |
| Avatar | Live2D | catálogo, close no rosto, boca e expressões + canvas embutido |

## O que ela faz

- Conversa por **texto e voz** em português (push-to-talk).
- **Memória de longo prazo**: histórico pesquisável + fatos que ela extrai sozinha das conversas
  ("gosta de café", "trabalha de manhã", "tem um gato chamado Tofu").
- **Fala em tempo real**: o texto chega em streaming e cada frase é sintetizada e tocada em sequência,
  com boca/expressão reagindo ao áudio.
- **Câmera opcional**: mostre um objeto, um corte de cabelo ou sua expressão e ela comenta; no modo
  **Assistente em tempo real** ela olha sozinha de tempos em tempos e só fala quando algo muda.
  Também lê texto (OCR local) e lista objetos da cena.
- **Cérebro híbrido**: OpenRouter, Ollama local ou qualquer API OpenAI-compatível, trocável por config.
- **Ferramentas locais de arquivo**: lê e edita texto/CSV, planilhas XLSX, PDF e DOCX, lista e
  pesquisa pastas e transcreve áudios — usando Python local, sem depender da LLM.
- **Aprendizado com você**: guarda preferências, apelido, estilo de fala e lembretes em SQLite e
  adapta o jeito de responder; tudo pode ser visto, ensinado ou apagado na interface.
- **Modo local**: com um clique (ou sem internet), ela continua respondendo com o que aprendeu,
  com a memória e com as ferramentas de arquivo. Para conversas ricas offline, use Ollama.
- **Casa inteligente local (MVP)**: controla luzes, tomadas e fechaduras Wi-Fi por voz ou pelo
  painel 🏠, com confirmação para ações críticas, auditoria e um simulador para testar sem aparelho.
- **Echo local**: o Echo na mesma rede controla luzes e tomadas da Miko por voz através de uma
  ponte Hue emulada (SSDP + HTTP), sem conta Amazon nem tokens da Miko; anúncios, rotinas e volume
  no Echo continuam opcionais via AlexaPy na nuvem.
- **Modo Gaming local**: ponte em `127.0.0.1` (com token) para mods/scripts de jogo; modos
  narrar/coach/copiloto/jogador virtual, ações allowlist com confirmação, auditoria e um jogo de
  teste. Inclui o mod Fabric **Miko Bridge** para Minecraft Java 1.21.1, com fake player separado
  (Carpet) controlado por voz/chat/agente.
- **Acesso pelo celular/tablet**: HTTPS local com mkcert, pareamento por código/QR e PWA. Texto,
  voz, câmera e casa funcionam na mesma Wi-Fi; cada aparelho pareado pode ser revogado no PC.

## Requisitos

- Windows 10/11, Linux ou macOS
- **Python 3.11–3.13** (recomendado 3.13). No 3.14+ o chat e a voz funcionam, mas o STT local
  (`faster-whisper`) ainda não tem wheels de onnxruntime/ctranslate2.
- Navegador moderno (Chrome/Edge recomendados para voz)
- Conexão com a internet se usar edge-tts e/ou OpenRouter. Com Piper + Ollama tudo roda offline
  (no Windows, o SAPI fica como reserva).
- Para usar no celular com voz/câmera: **mkcert** e o certificado local instalado uma vez no
  aparelho (o script `scripts/network-setup.ps1` guia tudo).

## Início rápido (Windows)

```powershell
git clone https://github.com/LordySavitar/miko-companion.git
cd miko-companion
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Depois, para rodar:

```powershell
.\scripts\start.ps1              # em primeiro plano (fecha junto com o terminal)
.\scripts\start-background.ps1   # em segundo plano, sobrevive ao terminal; logs em data\
.\scripts\stop.ps1               # para o servidor
```

Abra <http://127.0.0.1:8780>.

Na primeira vez:

1. Abra **Configurações** (engrenagem), preencha seu nome e cidade.
2. Escolha o cérebro:
   - **OpenRouter** (recomendado): crie uma chave em <https://openrouter.ai/keys> e coloque
     `OPENROUTER_API_KEY=...` em `.env` (copie de `.env.example`).
   - **Ollama**: instale <https://ollama.com>, rode `ollama pull qwen2.5:7b` e mude
     `"provider": "ollama"` em `settings.json`.
3. Clique no microfone e fale (ou digite). Clique na página uma vez para liberar o áudio.

## Início rápido (Linux/macOS)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # preencha a chave
.venv/bin/python -m app
```

## Configuração

`settings.json` (criado a partir de `config/settings.example.json` no primeiro start):

```jsonc
{
  "port": 8780,
  "llm": {
    "provider": "openrouter",          // openrouter | ollama | openai
    "model": "openai/gpt-4o-mini",     // ex.: "google/gemini-2.5-flash", "qwen2.5:7b"
    "base_url": "",                    // vazio = padrão do provedor
    "temperature": 0.8,
    "max_tokens": 400
  },
  "tts": {
    "backend": "auto",                 // auto | edge | sapi | piper | none
    "voice": "pt-BR-ThalitaNeural",
    "rate": "+4%",
    "pitch": "+8Hz",                   // tom natural; o perfil fofa usa +25Hz
    "volume": "+0%",
    "piper_bin": "",                   // vazio = detecta .venv/Scripts/piper.exe
    "piper_model": "",                 // vazio = usa data/models/piper/*.onnx
    "sapi_voice": "",                  // vazio = escolhe Maria/pt-BR no Windows
    "sapi_pitch": "0%"                 // pitch do SAPI (SSML)
  },
  "stt": { "enabled": true, "model": "small", "language": "pt" },
  "vision": {
    "enabled": true,                   // liga/desliga a câmera e a visão
    "provider": "auto",                // auto | cloud | local
    "model": "",                       // nuvem (vazio = mesmo modelo do chat)
    "local_model": "moondream",        // visão local: moondream (leve) ou qwen3.5:4b (qualidade)
    "local_mode": "describe",          // o modelo local descreve; o chat responde
    "mode": "auto",                    // auto | describe | read | objects
    "realtime_mode": "describe",       // modo usado no assistente em tempo real
    "ocr_lang": "pt",                  // OCR local (RapidOCR)
    "objects_max": 8,                  // máximo de objetos na lista
    "min_brightness": 28,              // quality gate da câmera
    "min_contrast": 12,
    "min_sharpness": 18,
    "keep_alive": "5m",                // descarrega o Moondream da RAM
    "max_pixels": 768,
    "caption_language": "en",          // Moondream entende melhor inglês
    "similarity": 0.82,                // cena “igual” no modo tempo real
    "interval": 20,                    // segundos entre olhadas (nuvem)
    "local_interval": 30,              // intervalo sugerido com visão local
    "min_gap": 8                       // intervalo mínimo entre comentários proativos
  },
  "files": {
    "enabled": true,                   // leitura/escrita de arquivos por voz ou painel
    "roots": ["workspace"],            // pastas permitidas (nada fora delas é acessível)
    "allow_write": true,               // false = só leitura
    "max_read_kb": 2048,
    "max_write_kb": 2048,
    "max_audio_mb": 60,
    "max_upload_mb": 25,
    "ocr": true,                       // ler PDFs escaneados (rapidocr)
    "max_ocr_pages": 8                 // limite de páginas por OCR (CPU)
  },
  "learning": {
    "enabled": true,                   // injeta aprendizados no prompt
    "auto_learn": true,                // captura preferências sozinha na conversa
    "max_items": 200
  },
  "home": {
    "enabled": true,                   // painel 🏠 e comandos de casa
    "allow_private": true,             // aceita IPs da rede privada (192.168/10/172.16)
    "allowlist": [],                   // CIDRs extras, se precisar
    "require_confirmation": true,      // fechadura/portão/aquecedor pedem “sim”
    "confirmation_ttl": 60,            // segundos para confirmar
    "timeout": 3.0,                    // timeout de rede por aparelho
    "fake_device_url": "http://127.0.0.1:8791"
  },
  "network": {
    "enabled": false,                  // true = aceita celular/tablet na rede local
    "host": "0.0.0.0",                 // bind quando enabled
    "https": false,                    // o network-setup.ps1 ativa com certificado
    "certfile": "data/certs/miko.pem",
    "keyfile": "data/certs/miko-key.pem",
    "hostname": "miko.local",          // endereço estável via mDNS
    "mdns": true,                      // anuncia miko.local com o IP atual
    "allowed_hosts": [],               // nomes extras, se usar DNS local
    "session_days": 30,                // validade do cookie de um aparelho pareado
    "pairing_ttl": 300,                // validade do código de 6 dígitos
    "pairing_attempts": 5,
    "pairing_window": 300
  },
  "offline": {
    "fallback": true,                  // se a LLM falhar, responde localmente
    "force_local": false,              // modo local sempre ligado
    "chain": ["cloud", "ollama", "local"],  // ordem dos cérebros
    "cloud_cooldown": 60               // segundos sem tentar a nuvem após falha
  },
  "local": {
    "profile": "leve",                 // leve (~2,6 GB) | qualidade (~5 GB)
    "ollama_url": "http://127.0.0.1:11434",
    "chat_model": "qwen2.5:3b",        // modelo do perfil leve
    "num_ctx": 4096,
    "recent_turns": 6,                 // histórico menor para modelos 3B
    "learnings_limit": 10,
    "embeddings": true,                // busca semântica local
    "embedding_model": "intfloat/multilingual-e5-small"
  },
  "avatar": {
    "mode": "auto",                    // auto | live2d | doll
    "model": "",                       // /models/Pasta/Modelo.model3.json
    "zoom": 1.0,                       // 1.0–3.0 (close no rosto ~2.0)
    "offset_x": 0.0,                   // deslocamento horizontal
    "offset_y": 0.0,                   // sobe/desce o enquadramento
    "focus": "face",                   // face | full
    "mouth_gain": 1.7,                 // intensidade da boca
    "expressions": {}                  // mapa opcional humor → nome
  }
}
```

Segredos ficam **só** no `.env`:

```
OPENROUTER_API_KEY=sk-or-v1-...
# OPENAI_API_KEY=...
```

### Voz

- **Motor de voz** em **Configurações → Voz**:
  - **Automático**: Edge → Piper → Kokoro → SAPI;
  - **Edge**: só nuvem (precisa de internet; o texto vai para a Microsoft);
  - **Piper**: só local (CPU, sem internet);
  - **Kokoro**: local, ONNX, mais expressivo que o Piper (voz oficial Miko — Final C + 3 vozes pt-BR);
  - **Windows SAPI**: só a voz do Windows;
  - **Nenhum**: só texto.
  O **Modo local** força Piper/Kokoro/SAPI mesmo que o motor esteja em Edge/Automático.
- **edge-tts** (padrão online): vozes neurais da Microsoft, grátis e sem chave, mas exige internet.
  O padrão é a **Thalita natural** (`+4%` de velocidade, `+8Hz` de pitch). O perfil
  **Thalita fofa** (`+8%`, `+25Hz`) continua disponível para quem prefere um tom mais agudo.
  Vozes pt-BR: `pt-BR-ThalitaNeural`, `pt-BR-FranciscaNeural`, `pt-BR-AntonioNeural`.
  A variante `pt-BR-ThalitaMultilingualNeural` foi removida do padrão porque o ataque das
  frases curtas ("Oi!", "Claro!") soa áspero; a voz padrão pt-BR começa limpa.
  Listar todas: `python -m edge_tts --list-voices | findstr pt-BR`.
- **Piper** (offline, prioridade local): modelo neural leve e natural. É o motor local
  principal, no Windows e no Linux/macOS. Na sua instalação: `pt_BR-helena-medium`.
  O seletor lista **todos os `.onnx` instalados** em `data/models/piper/` (cada voz pode ser
  ouvida e escolhida; a escolha fica em `tts.piper_model`).
- **Kokoro** (offline, opcional): Kokoro-82M em ONNX/CPU, sem PyTorch. O `voices-v1.0.bin`
  traz 3 vozes pt-BR (`pf_dora` Dora feminina, `pm_alex` Alex masculina e `pm_santa` Santa
  masculina) e o blend oficial **Miko — Final C** (padrão): mistura local dos vetores
  `pf_dora 48% + af_nicole 31% + af_kore 12% + if_sara 9%`, speed 0.99×, escolhida na
  audição para um tom jovem, rouco/sensual e expressivo em português. O seletor mostra chips
  com prévia para cada voz e salva em `tts.kokoro_voice`. Mais entonação que o Piper, com
  ~350 MB de modelo e ~565 MB de RAM quando carregado. Frases longas (10–20+ tokens) rendem
  melhor que interjeições isoladas.
- **SAPI** (reserva no Windows): voz do próprio sistema (`Microsoft Maria Desktop`, pt-BR),
  usada se o Piper não estiver disponível ou falhar. Não baixa modelo.
- **none**: só texto.

**Continuidade:** o cliente corta o silêncio artificial que o edge-tts coloca no fim de frases
curtas (ex.: `Claro!` vinha com ~1,3 s de cauda; fica ~0,18 s). Frases curtas iniciais também
esperam até 1,5 s pelo próximo áudio antes de começar, para não abrir um buraco no meio da fala.
O servidor aquece a conexão do edge-tts no startup/reconexão. Ainda assim, o edge pode ficar
mais lento que o tempo real em alguns momentos; para conversa contínua e 100% local, use
**Piper** no seletor de motor.

**Volume:** os motores têm níveis de saída diferentes (Piper é o mais alto; Kokoro, Edge e SAPI
saem vários dB abaixo). O player mede o RMS de cada áudio e aplica ganho para todos ficarem no
mesmo volume percebido, com um compressor segurando os picos. Isso vale para a fala e para o
botão **▶ Ouvir**, no desktop e no celular.

### Kokoro pt-BR (local, opcional)

O **Kokoro-82M** roda em ONNX/CPU, sem PyTorch, com 3 vozes pt-BR (`pf_dora` feminina,
`pm_alex` e `pm_santa` masculinas) e a voz oficial **Miko — Final C**, um blend dos vetores
de estilo de `voices-v1.0.bin` (`pf_dora 48% + af_nicole 31% + af_kore 12% + if_sara 9%`,
speed 0.99×). Ele fica no meio entre o Piper (mais rápido, mais neutro) e o edge (mais
natural, mas lento/variável).

Para instalar/rodar:

```powershell
pip install -r requirements-kokoro.txt
# baixe kokoro-v1.0.onnx e voices-v1.0.bin em data/models/kokoro/
python scripts\bench_kokoro.py   # opcional: benchmark e WAVs de amostra
```

- **Configurações → Voz → Motor de voz → Kokoro**: ativa a voz local.
- **▶ Kokoro · Miko — Final C / Dora / Alex / Santa**: cada chip ouve e ativa a voz sem sair
  da tela; escolher uma voz já troca o motor para Kokoro e persiste em `settings.json`.
- O blend **Miko — Final C** não adiciona arquivos nem treino: o `KokoroEngine` resolve a
  média ponderada dos vetores de estilo na síntese e mantém a receita no código
  (`KOKORO_BLENDS`, em `app/tts_kokoro.py`). A audição que escolheu a voz ficou em
  `scripts/audition_kokoro_voices.py` (rodadas 1–4).
- Rotas: `GET /api/tts/preview?profile=kokoro&voice=pm_alex`,
  `POST /api/tts/kokoro-voice` e `POST /api/tts/piper-voice` (a voz Piper escolhida fica em
  `tts.piper_model`; a prévia aceita `voice=pt_BR-helena-medium`).
- Cache separado por motor/voz/velocidade; o ritmo da personalidade vira `speed`.
- 100% local, sem tokens e sem internet.
- Carregamento sob demanda: o modelo só entra na RAM quando Kokoro é usado.
- Ao trocar para outro motor, o Kokoro é descarregado da RAM.

No PC atual (voz base `pf_dora`): carregamento ~0,93 s, **RTF médio 0,26** (≈4× mais rápido
que o tempo real), RAM de pico ~565 MB. O blend Miko — Final C usa o mesmo modelo e custo de
CPU; os WAVs de comparação ficam em `data/models/kokoro/samples/`.
Licenças: Kokoro-82M/vozes Apache-2.0; `kokoro-onnx` MIT.

#### TTS pesado experimental (F5-TTS e Qwen3-TTS 0.6B)

Os dois testes rodam em venvs isolados com PyTorch CUDA — sem entrar no `requirements.txt` nem
no runtime padrão da Miko.

**F5-TTS PT-BR** (`scripts\bench_tts_heavy.py`, `firstpixel/F5-TTS-pt-br`, pesos CC-BY-NC-4.0,
uso não comercial). Na GTX 1660 Ti (6 GB), com `nfe=16` e `float32`:

- carregamento ~3,5 s e ~1,4 GB de VRAM só do modelo (~2,6 GB no total com o resto da GPU);
- 5 frases pt-BR: 5,4–7,8 s por frase, **RTF médio ~1,49** (mais lento que o tempo real);
  com `nfe=8` o RTF cai para ~0,94, mas a qualidade piora;
- `float16` foi bem mais lento que `float32` nos testes desta GPU (por isso o script usa fp32);
- ~1,35 GB de checkpoint + vocoder (`charactr/vocos-mel-24khz`) baixado pelo `f5-tts` na
  primeira execução.

**Qwen3-TTS 0.6B Base** (`scripts\bench_tts_qwen.py`, `Qwen/Qwen3-TTS-12Hz-0.6B-Base`,
Apache-2.0, ~2,5 GB com tokenizer, clonagem de voz a partir de uma amostra pt-BR do Kokoro):

- `float16` **falha** na Turing com `CUDA error: device-side assert triggered` (issue #43 do
  Qwen3-TTS; o mantenedor recomenda `float32` em GPUs sem `bfloat16`);
- `bfloat16` roda usando ~3,1 GB no total, mas fica mais lento (RTF ~3,2);
- `float32` é o caminho estável: carga ~2,7 s, prompt de voz ~0,9 s, **~5,4–5,6 GB no total da
  GPU** (pico de ~4,8 GB alocados pelo PyTorch) e 9,5–20,9 s por frase, **RTF médio ~2,77**
  (mais lento que o F5-TTS e ~10× mais lento que o Kokoro);
- 5 WAVs pt-BR em `data/models/tts/qwen3-tts/out/` (`qwen_01.wav`–`qwen_05.wav`);
- o Whisper pequeno reconheceu as frases em português, com pequenos desvios de pronúncia
  (`Miko` → “Amico”, `Fire TV` → “fir TV”); vale ouvir os WAVs antes de considerar um backend;
- o pacote avisa que SoX não foi encontrado; os WAVs funcionaram sem ele, mas outros formatos
  de áudio podem exigir a instalação.

O Qwen3-TTS 1.7B (mais qualidade) pede ~4–6 GB só do modelo em `bf16` e mais ainda em `fp32`,
então não cabe com folga em 6 GB.

O **Kokoro continua sendo o TTS local recomendado** (RTF ~0,26 em CPU, ~565 MB de RAM,
Apache-2.0, sem PyTorch). Nenhum dos TTS pesados foi integrado ao runtime porque, em 6 GB, ficam
mais lentos que o tempo real e disputam VRAM com o Qwen 3.5 4B (e o F5 tem pesos não comerciais).
Rodando o F5 junto com o Qwen 3.5 4B já carregado no Ollama, a VRAM estourou e uma frase curta
levou ~40 s; o Qwen3-TTS 0.6B já usa ~5,6 GB sozinho. Um backend pesado futuro precisaria
descarregar o Ollama antes (ou rodar em outra GPU); por enquanto os scripts e os WAVs em
`data/models/tts/f5-ptbr/out/` e `data/models/tts/qwen3-tts/out/` (fora do git) ficam para
avaliação.

#### Voz offline (Piper e SAPI)

A cadeia `auto` é: **edge-tts → Piper → Kokoro → SAPI (Windows) → só texto**. Se o edge falhar
ou estiver offline, o Piper assume; o Kokoro entra depois do Piper e o SAPI por último.

**Piper (padrão offline):**
- Voz padrão: **Helena** (`pt_BR-helena-medium`, 22 kHz, MIT), em `data/models/piper/`.
- O projeto fixa **`piper-tts==1.8.0`**: a 1.9.x troca letras acentuadas por `?` no phonemizer
  embutido (`café` → `caf?`). A 1.8.0 pronuncia “café, pão, coração, avô, avó, três” corretamente.
- Em caminhos com caracteres não-ASCII (ex.: `Projeto Padrão`), a Miko copia o `espeak-ng-data`
  para um diretório ASCII e passa o caminho explicitamente ao Piper.
- O ritmo da personalidade vira `length_scale` (devagar 1,18 · normal 1,0 · rápido 0,89), com
  cache separado por variante. O cache também inclui a versão do motor para não reaproveitar
  áudio antigo após upgrade.
- **Configurações → Voz → ▶ Voz offline (Piper)** testa a voz; o selo `voz offline` aparece no topo.

**SAPI (reserva no Windows):**
- Voz detectada automaticamente (`Microsoft Maria Desktop`); dá para fixar outra em `tts.sapi_voice`.
- Acentos e pontuação são resolvidos pelo próprio Windows; nada de phonemizer externo.
- Pitch via SSML (`tts.sapi_pitch`, padrão `0%`) e ritmo pela personalidade (devagar/rápido).
- **Configurações → Voz → ▶ Reserva do Windows (SAPI)** testa a voz.

### Consumo de tokens

O servidor soma `usage` de cada chamada (entrada + saída) e guarda por dia em
`data/usage.db` — sem dependências. Aparece no topo (⚡ tokens de hoje) e em
**Configurações → Consumo de tokens**, com total acumulado, nº de chamadas e custo
quando o provedor informa (OpenRouter informa créditos; Ollama é grátis; servidores
OpenAI-compatíveis sem `usage` caem numa estimativa por caracteres, marcada como
"estimado"). O botão **Zerar contador** limpa o histórico.

Para ver sem abrir a interface: `GET /api/usage`; para zerar: `POST /api/usage/reset`.

Rotas novas (todas locais): `GET /api/files?path=`, `GET /api/files/read`, `GET /api/files/raw`,
`POST /api/files/write`, `/api/files/replace`, `/api/files/table`, `/api/files/cell`,
`GET /api/files/search?q=`, `POST /api/files/upload`, `POST /api/files/folder`;
`GET/POST /api/learning`, `DELETE /api/learning/{id}`, `POST /api/learning/wipe`,
`POST /api/learning/forget`; `GET/POST /api/offline`; `GET /api/local/status`,
`POST /api/local/install`, `GET /api/local/job`, `POST /api/local/job/cancel`,
`POST /api/local/warmup`, `POST /api/local/remove`; `POST /api/embeddings/rebuild`;
`GET/PUT /api/style`, `POST /api/style/reset`, `POST /api/style/import`, `POST /api/style/preview`;
`GET /api/vision/status`, `POST /api/vision/provider`, `POST /api/vision/config`,
`POST /api/vision/warmup`;
`POST /api/tts/profile`; `GET /api/home`, `GET/POST /api/home/devices`,
`POST /api/home/devices/{id}/action`, `POST /api/home/confirm`, `GET/POST /api/home/scenes`,
`POST /api/home/scenes/{id}/run`, `GET /api/home/audit`, `POST /api/home/discover`,
`POST /api/home/simulator`; `GET /api/auth/status`, `POST /api/auth/pair`,
`POST /api/auth/logout`, `GET /api/network`, `POST /api/network/pairing`,
`GET /api/network/qr`, `DELETE /api/network/devices/{id}`, `POST /api/network/revoke-all`,
`POST /api/network/config`, `GET /api/ping`.

### Habilidades, ferramentas e rotinas

A Miko tem uma camada de **ferramentas** e um **planejador**. Em pedidos de tarefa
(“quais arquivos existem na pasta?”, “procure pizza nos arquivos”, “que horas são?”), o
planejador escolhe uma ferramenta local, executa e só então o cérebro normal responde em
português. Conversa normal não passa pelo planejador.

Ferramentas disponíveis:

- leitura: `files_list`, `files_read`, `files_search`;
- memória: `memory_recall`, `memory_remember`;
- hora: `time_now`;
- escrita (opt-in): `files_write`, `files_delete` — só dentro do `workspace`, com confirmação
  e backup/lixeira;
- casa (opt-in): `home_status`, `home_control` — controle pede confirmação.

O padrão continua somente leitura. **Configurações → Habilidades → Permissões do agente**
liga `write` e `home`; toda ação de risco abre um modal com resumo, passos e prévia/diff antes
de executar. Ações de escrita pelo agente guardam backup em `data/backups/` (restaurável na
auditoria) e o `files_delete` move para `workspace/.trash`. Comandos explícitos do usuário
("salve o arquivo X com…") continuam imediatos; o modal vale para o agente/rotinas.

O planejador recebe o histórico recente e o último resultado de ferramenta. Depois de a Miko
listar um arquivo e perguntar se pode ler, responda “Sim” ou “Leia”: o `files_read` é chamado
no arquivo citado (se houver só um, sem depender do planejador). “Sim”/“Não” só são tratados
como confirmação da casa quando existe uma ação de casa pendente; caso contrário, seguem para
o agente/chat.

Permissões:

```jsonc
"agent": {
  "enabled": true,
  "max_steps": 3,
  "allowed_permissions": ["read", "memory", "time", "routines"],
  "confirmation_ttl": 120
}
```

`allowed_permissions` controla o que o planejador pode executar. A lista padrão não inclui
`write` nem `home`: o agente não escreve arquivos nem aciona a casa sozinho. Ao ligar, cada
escrita/controle pede confirmação e é registrado em `data/audit.db` (com `content` redigido).
Comandos explícitos de arquivo continuam no caminho determinístico de sempre.

Rotinas:

- `reminder` — uma vez (“me lembre amanhã às 8h de tomar água”);
- `daily` — todos os dias ou em dias específicos (“todos os dias às 7h…”);
- `interval` — a cada N minutos/horas;
- `phrase` — gatilho por frase (“quando eu disser ‘modo trabalho’, faça…”). A ação é planejada
  em passos de ferramenta na criação.

```jsonc
"routines": {
  "enabled": true,
  "check_interval": 15,
  "max_items": 100
}
```

O agendador roda dentro do servidor e entrega o lembrete como uma fala proativa (texto + voz)
quando o app está aberto. Os dados ficam em `data/routines.json`, fora do git. Na interface:
**Configurações → Habilidades** lista as ferramentas, cria/edita rotinas e mostra o que está
ativo. As rotinas também podem ser criadas pelo chat.

Rotas: `GET /api/tools`, `POST /api/agent/permissions`, `GET /api/tools/audit`,
`GET /api/tools/backups`, `POST /api/tools/backups/{id}/restore`, `GET/POST /api/routines`,
`POST /api/routines/{id}/toggle`, `DELETE /api/routines/{id}`.

O WebSocket ganhou `tool_confirm`: o servidor envia a solicitação com passos e preview; o cliente
responde `{"type": "tool_confirm", "id": ..., "allow": true|false}`. Digitar "sim"/"não" enquanto
há confirmação pendente também funciona (útil no celular/voz).

### Habilidades declarativas (receitas)

Além de rotinas simples, a Miko aceita **habilidades** em JSON versionado — sem código
arbitrário. Uma habilidade tem gatilho (`manual` ou `phrase`), entradas, passos de ferramenta,
saída e permissões declaradas:

```json
{
  "name": "Salvar resumo",
  "trigger": { "type": "manual", "phrases": [] },
  "inputs": [],
  "steps": [
    { "id": "ler", "tool": "files_read", "args": { "path": "NOTA.txt" } },
    {
      "id": "gravar",
      "tool": "files_write",
      "args": {
        "path": "resumo.txt",
        "mode": "overwrite",
        "content": "{{steps.ler.data.text}}"
      }
    }
  ],
  "output": "{{steps.gravar.summary}}",
  "confirm": "on_risk"
}
```

- **Variáveis:** `{{inputs.nome}}`, `{{steps.id.summary}}`, `{{steps.id.ok}}`,
  `{{steps.id.error}}`, `{{steps.id.data.chave}}`; sem expressões ou eval.
- **Confirmação:** passos somente leitura podem rodar antes para montar a prévia; qualquer
  passo com efeito colateral para no modal `tool_confirm` com o diff já resolvido.
  Aprovar executa o restante (tudo ou nada para efeitos); cancelar não altera nada.
- **Dry-run:** `POST /api/skills/{id}/dry-run` valida e mostra passos/permissões/riscos sem
  executar. A UI tem **Testar** e **Executar**.
- **Versões:** cada edição cria uma versão em `data/skills/<id>/versions/`; restaurar cria uma
  nova versão. Exclusão vai para `data/skills/.trash/`.
- **Criação pela Miko:** “quando eu disser ‘resumo do dia’, leia NOTA.txt e me resuma” gera um
  rascunho; nada é salvo até o clique em **Salvar e ativar** no modal de proposta.
- **Entradas pelo chat:** habilidade por frase com entrada obrigatória pergunta uma por uma no
  chat (texto, número, sim/não ou escolha), valida cada resposta e executa ao final; diga
  “cancelar” para sair. Agendar uma habilidade que exige entradas obrigatórias é recusado com
  orientação para executá-la pelo painel.
- **Agendamento:** uma rotina pode conter o passo `{"skill": "<id>", "inputs": {}}`. No chat:
  “todos os dias às 8h execute a habilidade Resumo do dia” ou “a cada 30 minutos rode a
  habilidade Resumo do dia”; a mesma sintaxe funciona em **Configurações → Rotinas**. A UI
  mostra a habilidade agendada na rotina e no cartão da habilidade, além do último status.
  Habilidades com escrita/casa/risco (ou `confirm: "always"`) **não rodam sozinhas pelo
  agendador**: ele registra `confirmation_required`, não altera arquivos e avisa no chat para
  executar/confirmar manualmente. Só habilidades somente leitura rodam automáticas.
- **Migração:** rotinas antigas de frase com passos viram habilidades na primeira carga
  (backup `data/routines.json.pre-skills.bak`); lembretes/diários/intervalo continuam rotinas.
- **Auditoria:** cada passo usa `source="skill:<id>@v<versão>"`; `meta.json` guarda último
  status e as 20 últimas execuções.
- **Limites:** `skills.max_steps` (10), `skills.max_inputs` (8), `skills.max_versions` (20),
  timeout de 30 s por passo.

Rotas: `GET/POST /api/skills`, `POST /api/skills/validate`, `PUT/DELETE /api/skills/{id}`,
`POST /api/skills/{id}/toggle`, `/duplicate`, `/dry-run`, `GET /api/skills/{id}/versions`,
`POST /api/skills/{id}/versions/{n}/restore`. WebSocket: `skill_run`, `skill_proposal` e o
`tool_confirm` já existente.

### Reconhecimento de voz

- No navegador: Web Speech API, sem instalar nada. Funciona melhor no Chrome/Edge.
- No servidor (já instalado): `faster-whisper` em CPU, modelo `small` int8. Quando disponível, o
  microfone passa a usar o servidor (melhor precisão e funciona offline). O modelo (~464 MB) é
  baixado na primeira transcrição e fica em `%USERPROFILE%\.cache\huggingface`.
  Precisa de **Python 3.11–3.13** (ainda não há wheels de onnxruntime/ctranslate2 para 3.14+).
  Para instalar em outra máquina: `.\scripts\setup.ps1 -STT` ou `pip install -r requirements-stt.txt`.

### Câmera e visão (opcional)

A câmera é **desligada por padrão** e só funciona depois de um clique seu. Na barra do topo:

- **📷** liga/desliga a câmera (o quadro aparece em um PiP no canto do avatar).
- **🔄** troca entre câmera frontal e traseira. No celular, a **traseira** é o padrão; no PC, a webcam.
- **👁** tira uma foto na hora e pergunta a opinião dela — bom para mostrar um objeto, uma roupa
  ou perguntar "como ficou meu cabelo?".
- **📖** lê o texto visível (placas, papéis, telas) com OCR local e mostra no painel.
- **🔎** lista os principais objetos da cena e comenta.
- O painel mostra o **thumbnail do quadro enviado** e a qualidade (brilho/nitidez).
  Se o quadro estiver escuro ou desfocado, a Miko pede outra foto em vez de inventar.
- **Configurações → Assistente em tempo real** liga o modo contínuo: a cada `vision.interval`
  segundos ela tira um quadro, compara com o anterior e só comenta se a cena mudou. Se achar que
  não vale interromper, responde `[silêncio]` e não fala nada.

O modo tempo real também abre o **microfone mãos-livres**: ele detecta quando você começa e termina
de falar, transcreve (faster-whisper local ou Web Speech) e envia a fala sozinho, sem segurar botão.
Enquanto a Miko está pensando ou falando, o microfone é pausado para ela não se ouvir; um clique no
ícone de microfone pausa/retoma a escuta. Desligar o modo tempo real fecha o microfone.

**Privacidade:** os quadros são capturados no navegador, reduzidos para no máximo 768 px (JPEG),
enviados por WebSocket na hora e **descartados**. O áudio da fala é enviado apenas para `/api/stt`
(transcrição local) e também é descartado. O Miko não grava imagem nem áudio em disco. No modo
`describe`, a imagem é enviada ao provedor de visão escolhido (OpenRouter/OpenAI/Ollama). Nos
modos `read`/`objects`, OCR e lista de objetos rodam localmente e a imagem não sai da máquina.

**Frame novo e qualidade:** antes de enviar, o app espera um quadro novo do vídeo (não reaproveita
um frame parado). No servidor, brilho, contraste e nitidez são medidos antes do Moondream; se a
imagem estiver escura/desfocada, a resposta é “não consigo ver bem” em vez de uma descrição
inventada. O thumbnail no painel mostra exatamente o que a Miko recebeu.

**Modelo:** se `vision.model` ficar vazio, a nuvem usa o mesmo modelo do chat — ele precisa aceitar
imagens. O padrão é `openai/gpt-4o-mini`, multimodal e barato.

```jsonc
// Nuvem: modelo barato e multimodal só para visão
"vision": { "enabled": true, "provider": "cloud", "model": "openai/gpt-4o-mini" }

// Visão local leve: Moondream descreve e o chat responde
"vision": {
  "enabled": true,
  "provider": "local",
  "local_model": "moondream",
  "local_mode": "describe"
}

// Visão local de qualidade (GPU, ~3 GB de VRAM): Qwen 3.5 4B
"vision": {
  "enabled": true,
  "provider": "local",
  "local_model": "qwen3.5:4b",
  "local_mode": "describe"
}
```

### Ler texto e reconhecer objetos (local)

- **OCR:** o RapidOCR já instalado para PDFs também lê quadros da câmera. O padrão é `pt`
  (também há `en`); o texto aparece em um painel com **Copiar**, **Salvar .txt** e **Perguntar**.
- **Objetos:** a Miko extrai da própria legenda os objetos que conhece e traduz os nomes para
  português. O Moondream atual não devolve uma lista confiável quando perguntado diretamente. Sem
  detector de caixas nesta versão.
- **Modos:**
  - `auto` — tenta OCR; se houver texto, usa o texto; se não, descreve e lista objetos;
  - `read` — só OCR;
  - `objects` — descrição + lista de objetos;
  - `describe` — só a descrição atual.
- **Tudo local:** OCR, lista de objetos e Moondream rodam no PC. Nos modos `read` e `objects`, a
  imagem **não** é enviada para a nuvem; o chat recebe apenas o texto/objetos.
- **Tempo real:** continua em `describe` por padrão. OCR a cada quadro seria pesado e repetitivo;
  use os botões 📖/🔎 ou aumente o intervalo.
- **Limites:** letra pequena, foto torta, reflexo ou baixa luz podem atrapalhar o OCR; a lista de
  objetos é aproximada e não substitui um detector dedicado.

### Visão local (Moondream ou Qwen 3.5 4B)

Dois modelos opcionais fora do perfil leve (ambos Apache-2.0):

- **Qwen 3.5 4B** (`qwen3.5:4b`, ~3,3 GB): opção de qualidade para PCs com GPU (6 GB+ de VRAM).
  Entende português, transcreve texto e descreve cenas com mais detalhe; a Miko envia
  `think: false` e usa 4K de contexto para a resposta sair direta.
- **Moondream** (`moondream`, ~1,7 GB, ~1,2 GB de VRAM): opção leve para PCs modestos/8 GB sem
  GPU. É rápido, mas tem contexto de 2K e português limitado; por isso recebe um prompt curto
  em inglês (`Describe this image.`) e devolve a descrição para o cérebro normal responder.

Instalação (escolha o modelo no seletor ou use o script):

```powershell
.\scripts\setup-local.ps1 -Only vision-qwen35   # Qwen 3.5 4B (qualidade, GPU)
.\scripts\setup-local.ps1 -Only vision          # Moondream (leve)
.\scripts\setup-local.ps1 -Only vision-all      # os dois
```

Ou **Configurações → Câmera e visão → Modelo de visão local → Instalar ...**. O status mostra
se o modelo escolhido está instalado e há botão para aquecer.

Como funciona:

1. o modelo local recebe o quadro e um prompt curto sem persona/histórico (Moondream em inglês;
   Qwen 3.5 4B em português, com `think: false` e fallbacks);
2. ele devolve uma descrição objetiva da cena (e o texto visível, no caso do Qwen);
3. o cérebro normal (nuvem, Ollama ou modo local) responde em português, com memória e estilo.

> O Moondream no Ollama 0.40.x fica em silêncio com prompts longos, então o texto enviado a ele
> é sempre uma frase curta. O Qwen 3.5 4B aceita prompts em português e devolve descrições/OCR
> bem melhores, mas usa ~3 GB de VRAM.

**Benchmark na GTX 1660 Ti (6 GB, Ollama 0.40.22)** — imagens sintéticas de documento e cena,
`python scripts\bench_vision.py`:

| Modelo | VRAM | Documento | Cena | Resultado |
|---|---|---|---|---|
| Moondream | ~1,2 GB | 5,7 s | 4,5 s | resposta vazia em português; leve/inglês |
| Qwen2.5-VL 3B | ~2,7 GB | 30,6 s | 13,4 s | OCR exato; cena só disse "SOL" |
| Qwen3-VL 4B Instruct | ~3,4 GB | 31,1 s | 14,9 s | boa descrição; errou o título |
| **Qwen 3.5 4B** | **~3,0 GB** | **12,8 s** | **10,4 s** | **melhor PT-BR, OCR e descrição** |

Os tempos incluem carregar o modelo do zero a cada imagem; com o modelo quente, a legenda do
Qwen 3.5 4B fica em ~8 s nesta GPU. Em 6 GB, visão Qwen + chat local 3B disputam VRAM: o Ollama
descarrega um para carregar o outro; para uso mais fluido, combine o Qwen 3.5 4B com chat na
nuvem ou use o Moondream como fallback leve. Em 8 GB sem GPU, o combo recomendado continua
**Moondream + chat na nuvem**.

O seletor **Provedor de visão** tem três modos:

- **Automático**: nuvem primeiro; cai para o modelo local se a nuvem estiver bloqueada/offline.
- **Nuvem**: só o modelo multimodal remoto.
- **Local**: só o modelo local escolhido; a imagem **nunca** sai da máquina. Se o chat estiver na
  nuvem, só a legenda é enviada — para 100% local, use também um cérebro local.

No modo tempo real com visão local, o intervalo sobe para ~30 s e a legenda é comparada com a
anterior; cenas parecidas resultam em `[silêncio]` sem chamar o chat. No Qwen 3.5 4B a legenda
leva alguns segundos; se quiser comentários mais frequentes, use uma GPU mais forte ou o
Moondream. A latência restante depende do cérebro.

**Privacidade:** com `provider: local`, a imagem não é enviada a nenhum provedor. A legenda é dado
derivado da imagem; se o chat for remoto, ela é enviada para gerar a resposta.

Cada olhada consome tokens (imagem + prompt). O modo tempo real foi feito para gastar pouco:
`interval` evita capturas demais, `min_gap` impede comentários seguidos e quadros praticamente
iguais são ignorados por um hash perceptual. Acompanhe no medidor ⚡ no topo.

A câmera usa `getUserMedia`, que o navegador só libera em **localhost/HTTPS**. Para desligar de
vez, use `"vision": { "enabled": false }` no `settings.json` e reinicie o servidor.

### Arquivos (leitura e edição)

O botão **📁** no topo abre o painel de arquivos. Tudo acontece dentro das pastas permitidas em
`files.roots` (padrão: `workspace/`, criada automaticamente). Nada fora delas é acessível e a
escrita pode ser desligada com `"allow_write": false`.

| Tipo | Leitura | Escrita |
|---|---|---|
| Texto/código (`.txt`, `.md`, `.py`, `.json`, `.log`…) | ✅ editor no painel | ✅ salvar/substituir |
| CSV/TSV | ✅ grade ou texto | ✅ grade/linha |
| Planilhas `.xlsx`/`.xlsm` | ✅ todas as abas | ✅ grade de células (`.xlsm` só leitura) |
| PDF | ✅ texto (pypdf) + **OCR** de escaneados | — |
| DOCX | ✅ parágrafos e tabelas | — |
| Áudio (MP3/WAV/OGG/M4A/FLAC) | ✅ transcrição local + forma de onda | — |

O painel também envia arquivos do seu PC (ou arraste e solte), cria pastas, abre e edita textos,
edita planilhas célula a célula (com abas), busca ocorrências, renomeia e move itens para uma
**lixeira local** (`workspace/.trash`, restaurável). Enquanto o painel está aberto, ele observa a
pasta e avisa quando aparece um arquivo novo. As bibliotecas usadas são open-source e entram em
`requirements.txt` (`openpyxl`, `pypdf`, `python-docx`, `rapidocr`, `pypdfium2`); sem elas, os tipos
correspondentes avisam o que instalar.

No player de áudio, a forma de onda é desenhada a partir do próprio arquivo e os trechos da
transcrição são clicáveis (pulam para o momento correspondente). Nada é gravado: o áudio é aberto
pelo próprio navegador e a transcrição acontece no seu PC.

```text
liste os arquivos
leia o arquivo relatorio.pdf
procure "orçamento" em docs
salve o arquivo recado.txt com: bom dia, Miko
```

Quando há LLM, o conteúdo lido entra como contexto para uma resposta natural; no modo local, a
própria Miko devolve o texto formatado. **Privacidade:** no modo remoto, o conteúdo lido é enviado
ao provedor do modelo apenas para gerar a resposta; nada é enviado se você só usar o painel ou o
modo local. Áudios transcritos não são gravados.

### Aprendizado e modo local

A Miko aprende sem depender de LLM: preferências ("gosto de café"), apelido ("me chama de Mi"),
estilo ("prefiro respostas curtas") e lembretes ("lembre que tenho prova sexta") vão para
`data/learning.db` (SQLite + FTS5). O bloco entra no prompt de forma curta e o painel
**Configurações → Ver aprendizados** lista, ensina e apaga itens. A captura automática pode ser
desligada com `"learning": { "auto_learn": false }`.

No chat:

```
lembre que eu gosto de café
o que você sabe sobre mim?
esqueça que eu gosto de café
```

**Modo local:** o interruptor em Configurações (ou `"offline": { "force_local": true }`) desliga a
LLM. A Miko continua respondendo com:
- aprendizados e fatos da memória;
- comandos de arquivo (listar, ler, procurar, escrever e transcrever);
- respostas determinísticas para hora, data, apresentação e saudações.

Com `"fallback": true`, se a nuvem falhar no meio da conversa ela também cai nesse modo e avisa.
Para conversas abertas **sem internet**, instale o [Ollama](https://ollama.com), rode
`ollama pull qwen2.5:7b` e use `"provider": "ollama"` — o resto (voz com Piper, STT com
faster-whisper, arquivos e aprendizado) já funciona offline.

### Personalidade

Ajuste como a Miko fala sem mexer na persona base. Tudo fica em `data/style.json` e vale na
nuvem, no Ollama e no modo local:

- **tom** (calmo, animado, brincalhão, direto), **tamanho** (1–2, 2–4 ou até 6 frases);
- **emojis** (nenhum, poucos, muitos), **formalidade** e **humor** (0–2);
- **ritmo da voz** no edge-tts: mais devagar (−15%), normal ou mais rápido (+12%);
- **como te chamar** e uma lista de assuntos a evitar.

Na interface: **Configurações → Personalidade → Ajustar personalidade**. O diálogo tem prévia ao
vivo (saudação, modo local e acolhimento), **Importar aprendizados** e **Restaurar padrão**.

Pelo chat, comandos explícitos (respondem na hora, sem depender da LLM):

```
fale mais devagar            fale mais rápido
seja mais breve              pode se alongar mais
mais engraçada               sem brincadeiras
sem emojis                   pode usar emojis
me chama de Mi               mais formal / mais informal
não fale sobre futebol       volte ao seu jeito normal
```

O perfil entra no prompt **depois** da persona, com precedência declarada, e o tamanho também
limita os tokens do modelo local. No modo local, as respostas prontas encurtam, perdem emojis e
usam o apelido. O ritmo entra na chave do cache de áudio, então o áudio antigo não é reaproveitado
com a velocidade errada. Nada é inferido de conversa aleatória: só comandos claros e o botão de
importar.

A persona base (`config/persona.md`) orienta reação antes da solução, no máximo uma pergunta de
acompanhamento, variação de aberturas (sem “Claro!”/frases de assistente), exemplos curtos de tom
e uso natural de ferramentas/habilidades (sem virar relatório). O bloco de resultado de
ferramenta pede para liderar pelo achado e evitar a pergunta genérica “o que você gostaria de
fazer?”; o horário do dia entra no prompt para a saudação se ajustar sem forçar.

### Memória de relacionamento e proatividade

**Memória de relacionamento** (`data/memory.db`, fora do git): além de fatos e histórico, a Miko
guarda notas por tipo — `memory`, `joke` (piada interna), `sensitive` (assunto sensível),
`promise` (promessa) e `open_loop` (assunto em aberto). Ficam disponíveis em
**Configurações → Memória** (adicionar, editar, esquecer) e pelo chat:

```
piada interna: o pato de chapéu
assunto sensível: trabalho do irmão
promessa: levar café sexta
assunto em aberto: como foi a entrevista
```

As notas entram no prompt em um bloco curto (`# Memória de relacionamento`), escolhidas por
palavra-chave e recência, com limite `memory.relationship_limit` (8). A extração periódica
(`_maybe_extract`) agora pede `facts`, `notes` e `summary` (aceita o array antigo por
compatibilidade) e guarda o resumo em `digests` por sessão, mostrando os últimos resumos na
tela. `POST /api/memory/wipe` também apaga notas e resumos. Rotas: `GET/POST /api/memory/notes`,
`PUT/DELETE /api/memory/notes/{id}`.

**Resumo rolante da conversa** (`memory.rolling_summary=true`, tabela `summaries` no
`data/memory.db`): quando as falas antigas saem da janela verbatim (padrão: últimas 6 + gatilho de
4 falas além disso), a Miko atualiza um resumo estruturado por sessão — assuntos, combinados,
pendências e tom — e o injeta no prompt como `# Resumo da conversa anterior`, sem apagar o
histórico original (FTS/embeddings continuam podendo recuperar detalhes). A atualização usa a LLM
quando disponível e cai em um resumo determinístico local (`Conversa recente:`) no modo offline ou
se a chamada falhar. O prompt agora tem **orçamento explícito de tokens**: primeiro descarta as
falas mais antigas da janela e depois comprime blocos opcionais (memória de relacionamento,
resumo, fatos, lembranças, aprendizados e resultado de ferramenta), protegendo `local.num_ctx=4096`
e reduzindo custo na nuvem; a última fala do usuário é sempre preservada.

- **Configurações → Memória**: liga/desliga o resumo rolante, mostra o resumo atual com quantas
  falas antigas ele cobre e permite **Limpar resumo desta conversa** (o histórico completo fica).
- Rotas: `GET/DELETE /api/memory/summary?session=...`, `POST /api/memory/rolling` (`enabled`).
  `POST /api/memory/wipe` apaga também os resumos.

**Proatividade opt-in** (`proactive.enabled=false` por padrão, estado em `data/proactive.json`):
em **Configurações → Proatividade** você liga/desliga, escolhe intensidade (`leve` só retoma
assuntos em aberto; `media` também manda um “oi” de vez em quando), horário silencioso
(padrão 22:00–08:00), máximo por dia (2) e se deve retomar assuntos em aberto. O agendador só
envia quando há conexão ociosa, respeita o intervalo mínimo (6 h), o limite diário e o silêncio;
assuntos em aberto são alternados para não repetir sempre o mesmo. `GET /api/config` traz o
status e `POST /api/proactive` salva as opções.

### Casa inteligente local (Wi-Fi, MQTT, BLE e descoberta)

O painel 🏠 controla aparelhos **na sua rede local**, sem nuvem e sem conta de fabricante.
Cobre **HTTP local** (Shelly, Tasmota, HTTP genérico), **MQTT local**, **Kasa/Tapo local**
(`python-kasa` opcional), **Bluetooth LE** (`bleak` opcional, com allowlist de UUIDs) e um
simulador. A descoberta procura aparelhos UPnP (SSDP), Kasa/Tapo, BLE (filtrado pela
allowlist) e brokers MQTT (`_mqtt._tcp.local.` via mDNS). Sensores e automações entram nas
próximas fases.

**Como testar sem hardware**

```powershell
python scripts\fake_device.py --port 8791 --name "Tomada do café" --kind plug
python scripts\fake_device.py --port 8793 --name "Luz da sala" --kind light
python scripts\fake_device.py --port 8792 --name "Porta da frente" --kind lock
```

Abra **🏠 Casa → Adicionar simulador** (ou cadastre manualmente em “Adicionar aparelho”) e
experimente:

```
acenda a tomada do café          a tomada do café está ligada?
deixa a luz da sala em 30%       aumenta a luz da sala em 20
destranque a porta da frente     sim
boa noite                        apague tudo
```

- **Ações críticas** (fechadura, portão, aquecedor) pedem confirmação explícita (`sim`/`não`),
  com timeout de 60 s. O executor valida capacidades e permissões; a LLM não escolhe URLs.
- **Auditoria local**: cada comando e resultado fica em `data/home.db` e aparece no painel.
- **Segurança**: só `localhost` ou IP privado/allowlist; sem redirects, com timeout curto.
  Credenciais e configuração ficam no SQLite local, nunca no repositório.
- **Cenas**: “boa noite” vem pronta (desliga tudo); crie outras no painel escolhendo ligar ou
  desligar todos os aparelhos compatíveis.

Rotas: `GET /api/home`, `GET/POST /api/home/devices`, `DELETE /api/home/devices/{id}`,
`POST /api/home/devices/{id}/action`, `POST /api/home/confirm`, `GET/POST /api/home/scenes`,
`POST /api/home/scenes/{id}/run`, `GET /api/home/audit`, `POST /api/home/discover`,
`POST /api/home/simulator`. `GET /api/home` também informa o status do MQTT em `mqtt`.

**MQTT local (opcional, `paho-mqtt`)**

```powershell
pip install -r requirements-mqtt.txt
python scripts\fake_mqtt_broker.py            # broker + aparelho de teste em 127.0.0.1:1883
python scripts\fake_mqtt_broker.py --mdns     # também anuncia _mqtt._tcp.local.
```

No painel, adicione um aparelho com adaptador **MQTT (broker local)**, por exemplo:
endereço `mqtt://127.0.0.1:1883`, tipo tomada/luz e configuração:

```json
{
  "state_topic": "miko/demo/state",
  "command_topic": "miko/demo/set",
  "brightness_topic": "miko/demo/brightness"
}
```

O simulador atende `ON`/`OFF`/`TOGGLE` em `miko/demo/set`, inteiro 0–100 em
`miko/demo/brightness` e publica `miko/demo/state` retido com
`{"state":"ON","brightness":80,"online":true}`. Configurações MQTT suportadas:

- broker: `broker` ou `address` (`mqtt://IP:porta` ou `mqtts://...`), `port`, `tls`,
  `username`, `password_env` (recomendado: nome da variável no `.env`), `keepalive`;
- tópicos: `state_topic`, `command_topic` e `<ação>_topic` (ex.: `brightness_topic`);
- payloads: `payload_on`, `payload_off`, `payload_toggle`, `brightness_payload` e
  `<ação>_payload`; strings aceitam `{value}`/`{action}`, e objetos são serializados em JSON;
- estado: `state_on`/`state_off`, `state_map` (mapa campo → caminho JSON), `brightness_field`,
  `temperature_field`, `locked_field`, `open_field`, `qos`, `state_wait`.

O adaptador só publica as ações conhecidas nos tópicos fixos do aparelho (a LLM não escolhe
tópico/payload), restringe o broker a `localhost`/IP privado/allowlist e não aceita usuário/senha
na URL. O último estado recebido dos state topics fica em cache para o painel e para o status.

**Kasa / Tapo local (opcional, `python-kasa`)**

```powershell
pip install -r requirements-kasa.txt
```

No painel, escolha o adaptador **Kasa / Tapo (local)** e informe **apenas o IP local** do
aparelho (ex.: `192.168.0.50`; também aceita `kasa://`/`tapo://`). Aparelhos mais antigos da
Kasa funcionam sem conta; aparelhos novos e a linha Tapo normalmente pedem a conta TP-Link:

- coloque `MIKO_KASA_USERNAME=...` e `MIKO_KASA_PASSWORD=...` no `.env` (ou use
  `KASA_USERNAME`/`KASA_PASSWORD`), ou defina `username` + `password_env` na configuração JSON
  do aparelho;
- em câmeras Tapo, ative a compatibilidade com terceiros no app Tapo quando necessário.

O adaptador aceita as ações fixas `on`, `off`, `toggle` e `brightness` (quando o aparelho
suporta brilho), restringe o endereço a IP local/privado/allowlist e lê o estado por
`update()` (online, ligado/desligado e brilho). `python-kasa` é uma dependência opcional
separada sob GPL-3.0-or-later; o código da Miko continua MIT e não importa a biblioteca sem
que o adaptador seja usado. Limitações: o protocolo é de terceiros e pode mudar com firmware;
a descoberta/ações dependem do modelo suportado pelo `python-kasa` (veja a lista oficial de
dispositivos suportados).

**Bluetooth LE local (opcional, `bleak`, allowlist por UUID)**

```powershell
pip install -r requirements-ble.txt
```

O BLE é **opt-in por allowlist**: em **🏠 Casa → Salvar BLE** (ou `home.ble_allowlist` no
`settings.json`) informe os **UUIDs de serviços GATT** permitidos (UUID curto de 16/32 bits ou
128 bits; a Miko normaliza). Allowlist vazia = BLE desativado, inclusive para descoberta/status.
O adaptador `ble` só usa características fixas da configuração do aparelho — a LLM nunca escolhe
UUID nem bytes livres — e recusa qualquer `service_uuid` fora da allowlist.

Exemplo de configuração JSON de um sensor que lê temperatura (int16 little-endian com escala):

```json
{
  "service_uuid": "181a",
  "state_char_uuid": "2a6e",
  "value_type": "int16le",
  "scale": 0.01,
  "state_key": "temperature"
}
```

- **Leitura:** `state_char_uuid` (ou `characteristic_uuid`) é lida ao consultar o status.
  `value_type`: `bool`, `uint8`, `int8`, `uint16/le`, `int16/le`, `uint32/le`, `int32/le`,
  `float32/le`, `text` ou `json` (com `state_map`); `state_key` define o campo (`on`,
  `brightness`, `temperature`, `humidity`, `value`…), com `scale`, `offset` e `unit` opcionais.
- **Comandos (opcional):** configure `command_char_uuid`, `command_encoding`
  (`hex`, `text`, `json` ou inteiro/float como `uint8`) e `command_payloads` por ação
  (`on`, `off`, `toggle`, `brightness`), com `{value}`/`{action}` e `write_response`
  (padrão `true`). Só ações configuradas são aceitas.
- **Descoberta:** usa `BleakScanner` filtrando pelos `service_uuids` da allowlist; candidatos BLE
  aparecem com **Usar BLE**, que preenche endereço e `service_uuid`, mas exigem que você complete
  as características no JSON antes de adicionar. API: `POST /api/home/ble` com
  `{"allowlist":["181a"]}` normaliza/salva a allowlist; `GET /api/home` mostra `ble.available` e
  `ble.allowlist`.
- **Limitações:** o protocolo GATT varia por modelo; não há pareamento/bonding automático nem
  leitura contínua em segundo plano — o status é lido sob demanda (e o alcance depende do
  adaptador Bluetooth do PC). `bleak` é MIT e continua opcional.

**Descoberta na rede local**

**🏠 Casa → Procurar dispositivos** (`POST /api/home/discover`) roda em paralelo SSDP/UPnP
(porta 1900), Kasa/Tapo (`python-kasa`), BLE (`bleak`, se houver allowlist) e mDNS para brokers
`_mqtt._tcp.local.` (usando `zeroconf` se instalado; caso contrário avisa e continua com os
demais). Aparelhos reconhecidos como Shelly/Tasmota/Kasa/Tapo aparecem com botão **Adicionar**;
os demais são listados como não reconhecidos (configure manualmente). Brokers encontrados
aparecem com **Usar broker** e aparelhos BLE com **Usar BLE**, preenchendo o formulário. A
descoberta só lista candidatos — nada é cadastrado sem seu clique — e a busca da descrição UPnP
só acessa URLs locais/privadas/allowlist. O tempo é ajustável em `home.discovery_timeout`
(padrão 2 s); o resultado traz `devices`, `brokers`, `warnings`, `mqtt_available`,
`kasa_available`, `ble_available`, `ble_allowlist` e `message`.

### Fire TV Stick Lite (controle local via ADB)

O adaptador `firetv` controla o Fire TV pela **rede local via ADB over TCP** (porta 5555), sem
nuvem. Requer a dependência opcional `adb-shell` (Apache-2.0):

```powershell
pip install -r requirements-firetv.txt        # ou .\scripts\setup.ps1 -FireTV
```

**Pareamento (uma vez):**
1. No Fire TV, ative **Configurações → Meu Fire TV → Opções do desenvolvedor → Depuração ADB**.
2. No PC, rode:
   ```powershell
   python scripts\firetv_pair.py --host 192.168.0.50
   ```
3. Quando o aviso de depuração aparecer na TV, aceite com o controle remoto. O script gera uma
   chave RSA local em `data\firetv\adbkey` (fora do git) e confirma a conexão.
4. Na Miko, abra **🏠 Casa → Adicionar aparelho**: nome (ex.: `Fire TV`), tipo **TV / Fire TV**,
   adaptador **Fire TV (ADB local)** e o IP do Fire TV. Opcionalmente, em Configuração JSON:
   `{"apps":{"YouTube":"com.amazon.firebat","Netflix":"com.netflix.ninja"}}` para ajustar a
   allowlist de apps (já há YouTube, Netflix, Prime Video, Disney+ e Spotify por padrão).

- **Controles:** play/pause, próximo/anterior, parar, home, voltar, direcional/OK, volume +/−,
  mudo e power (via API/agente/controle remoto), **abrir apps da allowlist** e status
  (app atual/modelo, melhor esforço). No chat: `pausa o fire tv`, `próximo no fire tv`,
  `abre o youtube na tv`.
- **Controle remoto no celular:** no cartão do Fire TV, o botão **📱 Controle remoto** abre uma
  tela em tela cheia otimizada para toque (PWA/pareamento HTTPS): D-pad com OK, voltar, home,
  mídia, volume/mudo, power e atalhos de apps, com feedback tátil e status ao vivo. A conexão ADB
  fica em cache por aparelho (reconecta se a TV dormir) para os toques responderem mais rápido.
- **Segurança:** o adaptador só aceita comandos fixos e packages da allowlist; nunca executa shell
  livre da LLM. Toda ação passa pelo `HomeService` com auditoria em `data/home.db`; a ferramenta do
  agente (`home_control`, permissão `home`) pede confirmação.
- **Limitações:** volume/power dependem de CEC/configuração e podem não funcionar em todos os
  Fire TV/TVs; alguns apps não expõem o app atual em `dumpsys` (status pode ficar vazio, mas os
  comandos funcionam). Manter a Depuração ADB ligada dá acesso amplo ao dispositivo — use só na
  rede local confiável.

### Echo / Alexa (ponte local Hue ou nuvem opt-in)

O **Echo** não expõe uma API local para a Miko fazê-lo falar ou executar rotinas. Por isso a
integração tem dois provedores independentes, escolhidos em **🏠 Casa → Echo / Alexa**:

1. **Ponte local (Hue emulado) — sem nuvem, padrão recomendado para controlar a casa.** O Echo
   descobre pontes Philips Hue na rede local por **SSDP** e as controla por **HTTP**; a Miko
   responde como uma ponte compatível (`Miko Casa`, API Hue v1) e traduz `on`/`off`/`bri`
   (brilho 0–254) para as ações fixas da Casa Inteligente. Nada disso usa conta Amazon, token ou
   biblioteca extra — é tudo stdlib do Python.
2. **Alexa na nuvem (AlexaPy, opt-in):** conector não oficial via conta Amazon, licença
   Apache-2.0, para mandar o Echo **falar**, **executar rotinas**, ajustar **volume** e **parar**.
   É o único caminho para essas ações porque o Echo não as aceita localmente.

**Ponte local — como usar:**

1. Em **🏠 Casa → Echo / Alexa**, escolha **Ponte local (Hue emulado) — sem nuvem**, ative o
   switch, mantenha a porta **80** (Echo mais novos só concluem a descoberta na porta 80; a porta
   é configurável em `alexa.local_port`), marque os aparelhos que o Echo pode controlar e clique
   em **Salvar**. A ponte sobe junto com o servidor e só aceita ligar/desligar/brilho nos
   aparelhos expostos.
2. No firewall do PC, permita **TCP 80** (API Hue) e **UDP 1900** (SSDP) na rede privada. Use IP
   fixo/reserva DHCP no PC: o Echo guarda o endereço da ponte. Se houver mais de uma placa de
   rede, fixe o IP em `alexa.local_ip` (vazio = detecta sozinho).
3. No app Alexa: **Dispositivos → Adicionar dispositivo → Luz → Philips Hue → descobrir**. A
   ponte aparece como **Miko Casa**; os aparelhos expostos viram luzes (com brilho quando o
   aparelho suporta). Dê nomes/ambientes e peça por voz: “Alexa, ligar luz da sala”,
   “Alexa, apagar a tomada do café”, “Alexa, brilho da luz da sala em 50%”.

- **O que expõe e segurança:** só entram aparelhos **não críticos** com liga/desliga que estejam
  marcados em `alexa.local_expose` (luzes, tomadas, aquecedores; fechadura, portão, sensores e
  TV nunca são expostos). O servidor local só responde a IPs de loopback/privados/link-local,
  ignora cores/efeitos e só executa `on`, `off` e `brightness` via `HomeService` (com a mesma
  auditoria da casa, mais o registro `bridge` em `data\alexa\audit.jsonl`). O ID da ponte fica em
  `data\alexa\hue_bridge.json` (fora do git). A LLM não participa e não há URL/tópico/comando
  livre. O status mostra ponte ativa, endereço, aparelhos expostos e erro de SSDP/porta.
- **Limites e transparência:** a Miko **não escuta** o Echo e não controla o Echo localmente; a
  ponte local faz o fluxo inverso (Echo → Miko → aparelhos). O reconhecimento de voz da Alexa
  continua usando a conta Amazon/Echo, e anúncios/rotinas/volume/parar só existem no provedor
  `alexapy`. O Echo fala com a voz da Alexa, não com a voz clonada da Miko. A ponte Hue foi
  escolhida em vez de Matter porque o Echo descobre pontes Hue nativamente e a implementação
  fica leve em Python puro; uma ponte Matter exigiria SDK C++/Node (o `python-matter-server` virou
  controlador em modo manutenção, não é ponte, e não tem wheel Windows), BLE/commissioning e
  stack TLS própria — pode entrar depois como sidecar opcional, sem substituir esta opção.
- **Nuvem opt-in (AlexaPy):** instale com `pip install -r requirements-alexa.txt` (ou
  `.\scripts\setup.ps1 -Alexa`) e conecte com `python scripts\alexa_login.py --email seu@email.com`.
  O script sobe um proxy local só em `127.0.0.1` e abre o login da Amazon no navegador; você digita
  senha, 2FA/OTP ou captcha na página e **a senha não é salva** — só o cookie de sessão fica em
  `data\alexa` (fora do git). Escolha o provedor **Alexa na nuvem (AlexaPy)**, ative e salve
  (`--enable` já ativa; `--debug`/`--timeout 600` ajudam a depurar). No chat funcionam comandos
  determinísticos sem LLM, como `fale no echo que a pizza chegou`, `execute a rotina cinema no
  echo`, `volume do echo em 40` e `pare o echo`; o agente tem `alexa_speak`, `alexa_routine`
  (com confirmação), `alexa_volume`, `alexa_stop` e `alexa_devices` (permissão `home`). Cada ação
  é auditada em `data\alexa\audit.jsonl`. Rotinas podem ter efeitos colaterais; no agente/UI
  pedem confirmação. O provedor fica desligado por padrão.
- **Rotas:** `GET /api/alexa`, `POST /api/alexa/config` (aceita `local_port`, `local_ip` e
  `local_expose`), `POST /api/alexa/devices`, `POST /api/alexa/speak`, `POST /api/alexa/routine`,
  `POST /api/alexa/volume`, `POST /api/alexa/stop`.

### Modo Gaming (ponte local, jogo de teste e Minecraft Fabric)

O **Modo Gaming** permite que a Miko acompanhe e controle jogos por uma ponte local
**sem nuvem**: um servidor HTTP/JSON em `127.0.0.1:8781` (configurável), fechado por
token (`X-Miko-Token`, guardado em `data/gaming/bridge.json`, fora do git) e que só
aceita conexões de loopback. O painel **🎮 Modo Jogo** mostra sessões, estado do jogo,
feed de eventos, confirmações pendentes, auditoria (`data/gaming/audit.jsonl`) e o
**jogo de teste** (`Mina de Teste (fake)`), que simula vida/fome/inventário/mobs e
serve para testar tudo sem abrir um jogo.

**Modos por sessão** (trocáveis no painel ou no chat com `miko, modo ...`):

- **Narrar** (`narrator`): só observa e responde na Miko; não manda comandos ao jogo.
- **Coach** (`coach`): dá dicas e pode falar no jogo (`say`); ações de controle ficam
  bloqueadas.
- **Copiloto** (`copilot`): pode agir, mas cada ação de controle exige confirmação.
- **Jogador virtual** (`virtual_player`): ações de risco `none`/`low` rodam direto;
  `medium`/`high` pedem confirmação. `stop` funciona em qualquer modo (parada de
  emergência) e o botão **Parar tudo** limpa a fila/pendências e manda `stop`.

**Chat do jogo e consciência da Miko:** quando um jogador chama `Miko`, `@miko` ou
`Miko, ...` no chat do Minecraft, o mod envia um evento estruturado; a Miko responde
no próprio chat do jogo (via `say`) e aparece no feed/auditoria. Comandos diretos
(`me segue`, `vem aqui`, `para`, `fala ...`, etc.) usam o parser determinístico;
perguntas livres passam pela LLM com o **contexto do jogo** (estado, modo, ações) e
**somente as ferramentas `game_*`** — sem acesso a arquivo/casa/write, mesmo que
essas permissões estejam ligadas no agente. No modo Narrar ela não manda comandos ao
jogo. O prompt principal também recebe um bloco `Modo Gaming` quando há sessão ativa,
então a Miko sabe que pode interagir com o jogo no chat normal. Para o agente usar
`game_state/game_action/game_say` no chat principal, marque **“Permitir que o agente
da Miko use as ferramentas de jogo no chat (permissão game)”** no painel 🎮 (ou em
Configurações → Permissões do agente); sem isso, os comandos `miko, ...` e o chat do
jogo continuam funcionando, mas o agente bloqueia essas ferramentas.

**Protocolo da ponte** (para mods/scripts; todos com `X-Miko-Token`):

- `POST /v1/register` — `client_id`, `adapter`, `version`, `game` e `actions`
  (`[{id, risk: none|low|medium|high, description}]`). O jogo define sua própria
  allowlist; a Miko recusa qualquer ação não declarada.
- `POST /v1/state`, `POST /v1/events`, `POST /v1/heartbeat` — estado/eventos limitados
  e sanitizados; texto de chat do jogo é **dado não confiável**.
- `GET /v1/commands?client_id=...` — fila de comandos allowlist; o adaptador executa e
  responde `POST /v1/result` (`command_id`, `ok`, `detail`, `state` opcional).
- `POST /v1/unregister` e `GET /v1/health`.

**API/painel:** `GET /api/gaming`, `POST /api/gaming/config` (`enabled`, `mode`,
`bridge_port`, `max_actions_per_minute`, `confirmation_ttl`), `/api/gaming/mode`,
`/api/gaming/select`, `/api/gaming/fake` (POST/DELETE), `/api/gaming/action`,
`/api/gaming/confirm`, `/api/gaming/panic` e `/api/gaming/token/rotate`. O agente ganhou
a permissão opt-in **`game`** (checkbox em Configurações) e as ferramentas `game_state`,
`game_action` e `game_say`. Comandos determinísticos no chat (prefixo `miko`):
`miko, status do jogo`, `miko, me segue`, `miko, vem aqui`, `miko, para`,
`miko, pega os itens`, `miko, ataca o zumbi`, `miko, usa a maçã`, `miko, coloca tocha`,
`miko, quebra pedra`, `miko, fala que chegou`, `miko, modo jogador virtual`,
`miko, confirma` e `miko, cancela`.

**Minecraft Java 1.21.1 (mod Fabric `Miko Bridge`):** o mod fica em
`gaming/minecraft-fabric/` e precisa de **Fabric API** e **Carpet Mod** (para o comando
`/player`/fake player; nenhum dos dois vem embutido). Compile com
`.\gradlew.bat build` naquela pasta, copie `build\libs\miko-bridge-0.2.0.jar` para
`mods`, cole o token do painel em `config/miko-bridge.json` (ou pela tela **K**) e entre
no mundo: o mod spawna o fake player **Miko** ao lado do jogador (nunca controla o
personagem do jogador). Ações: `say`, `follow_player`, `come_here`, `stop`,
`guard_area`, `collect_nearby_items`, `attack_hostile`, `use_item`, `place_block`,
`break_block` (risco alto, com confirmação) e automação `tend_crops`, `feed_animals`,
`manage_chests`, `start_automation`, `stop_automation`. O mod detecta citações a
`Miko`/`@miko` no chat e manda `sender`/`message`/`mention`; falhas do comando `/player`
geram evento `command_error`/aviso no log.

**Tela de opções dentro do Minecraft (tecla K; F8 = parar tudo):** abas para conexão,
skins locais (`config/miko-skins/*.png`, aplicadas só ao fake player e visíveis em
clientes com o mod), voz (TTS da Miko em WAV via `POST /v1/tts` da ponte local, volume,
testar/parar) e automação (Miko cuidadora: culturas, animais, baús vinculados, dormir
quando o jogador deitar, auto-cuidado e defesa; base/raio; baús de depósito/retirada
vinculados olhando para o baú). O HUD mostra tarefa/vida/fome e quando ela está falando.
A automação usa A\* simples e só mexe em baús vinculados; começa desligada. Texto
detalhado, configurações e limitações em
[`gaming/minecraft-fabric/README.md`](gaming/minecraft-fabric/README.md).

Próximas fases do Modo Gaming (ainda não implementadas): bot Lua P2 no Snes9x-rr
(Super Bomberman), coach/assists no Project64 (Super Mario Kart) e mod `.ts4script`
para The Sims 4 controlando outros Sims da casa.

### Rede local e celular (HTTPS + pareamento)

Por padrão a Miko escuta **só em `127.0.0.1`**. Para usar no celular/tablet na mesma Wi-Fi:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\network-setup.ps1
```

O script:

1. detecta o IP da LAN (ou usa `-Ip 192.168.x.x`);
2. verifica/instala o **mkcert**;
3. gera o certificado para `miko.local`, `localhost`, `127.0.0.1` e o IP atual;
4. copia o `rootCA.pem` para `data\certs\` e grava o IP em `cert-ip.txt`;
5. ativa `network.enabled`, `network.https` e `network.mdns` no `settings.json`;
6. libera **TCP 8780** e **UDP 5353 (mDNS)** no firewall conforme o perfil da rede;
7. em rede **Public**, avisa e **não** cria as regras sem `-AllowPublic`;
8. mostra o endereço estável e as instruções de instalação no Android/iPhone.

O endereço principal é **`https://miko.local:8780`**. O PC também funciona em
`https://127.0.0.1:8780`; o IP da LAN (ex.: `https://192.168.0.3:8780`) fica como fallback.

Depois:

1. instale `data\certs\rootCA.pem` no celular (uma vez). Sem cabo, rode
   `scripts\serve-ca.ps1` e abra `http://<ip-do-pc>:8781` no celular;
2. reinicie o servidor (`scripts\stop.ps1` e `scripts\start-background.ps1`);
3. abra `https://miko.local:8780` (ou escaneie o QR em **Configurações → Rede local**);
4. toque em **Parear aparelho** no PC e digite o código de 6 dígitos no celular.

#### IP dinâmico sem acesso ao roteador

A CA local é a âncora de confiança; o certificado do servidor é uma folha assinada por ela.

- **mDNS:** o PC anuncia `miko.local` com o IP atual; o celular usa sempre o mesmo nome.
  O certificado é para `miko.local`, então o IP pode mudar sem trocar o certificado.
- **Folha automática por IP:** se você usar o IP (ou o mDNS falhar), o servidor detecta o IP
  no startup e, se ele mudou, gera uma nova folha com mkcert usando a mesma CA. O celular já
  confia na CA; **não precisa reinstalar** o certificado.
- `data\certs\cert-ip.txt` guarda o IP da última folha; o painel mostra se o certificado cobre
  o IP atual.
- Se o IP mudar com o servidor rodando, `miko.local` continua funcionando. Para o fallback por
  IP, reinicie o servidor para carregar a nova folha.
- Em Android, se `miko.local` não resolver, use o fallback pelo IP; o certificado será válido
  para o IP atual após o startup.
- O cookie de pareamento é por origem. Se você já pareava pelo IP e passar a usar `miko.local`,
  pareie uma vez nesse novo endereço; depois o IP pode mudar sem perder o pareamento.

Validado em **Android e iPhone/iPad** (versão anterior): HTTPS, pareamento, texto, TTS, voz,
câmera, painel 🏠 e instalação como PWA. A troca frontal/traseira, o thumbnail e o quality gate
são novos; confirme no seu aparelho.

Se a rede estiver como **Pública** e você aceitar o risco, rode:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\network-setup.ps1 -AllowPublic
```

O mais seguro é mudar a rede para **Privada** no Windows e rodar o script sem esse parâmetro.

**Por que HTTPS?** O navegador só libera microfone e câmera em “contexto seguro”.
Em HTTP na LAN, texto, TTS e o painel 🏠 funcionam, mas voz/câmera ao vivo ficam bloqueados;
a Miko mostra um aviso e oferece enviar áudio/foto pelo gravador/câmera do sistema.

**Segurança**

- Cada aparelho pareado tem um cookie `HttpOnly`, `Secure`, `SameSite=Strict`; a lista fica em
  `data\network.json` e pode ser revogada no PC.
- Código de 6 dígitos com validade de 5 min e limite de 5 tentativas por 5 min.
- Validação de `Host`/`Origin` e bloqueio de requisições entre sites.
- `localhost` continua sem login; alterações de rede e revogação só pelo PC.
- `scripts\network-off.ps1` revoga todos os aparelhos e rotaciona o segredo ao desativar.
- **Nunca** faça port-forward da 8780 no roteador. Para acesso fora de casa, use Tailscale/WireGuard.

**PWA:** com HTTPS, a interface pode ser instalada na tela de início (Android/iPhone). O service
worker guarda só o shell (HTML/CSS/JS); API, áudio e WebSocket nunca entram no cache.

**Identidade visual:** o ícone oficial é o retrato roxo/laranja da Miko (cabelo preto/roxo, olhos
violeta, gargantilha), recortado em `ui/icons/`: `miko-192.png`, `miko-512.png`,
`miko-maskable-512.png`, `miko-180.png` (apple-touch), `favicon.ico`, `favicon-16.png`,
`favicon-32.png` e o master `miko-master.png`. O tema do app usa roxo/preto com acento laranja
`#f19855`. Para trocar a arte, substitua `data/reference/miko/retrato.jpg` (fora do git) e rode
`python scripts\build_miko_icons.py`; a imagem pixel art em `data/reference/miko/pixel.jpg` fica
como referência para o futuro kit PNGTuber.

**Notificações em segundo plano (Web Push):** em **Configurações → Notificações** dá para ativar as
notificações neste aparelho, enviar um teste e remover aparelhos. O servidor gera as chaves VAPID em
`data/vapid_private.pem`, guarda as assinaturas em `data/push_subscriptions.json` e o histórico/outbox
em `data/notifications.json` (tudo fora do git). O service worker (`ui/sw.js`) trata `push`,
`notificationclick` e `pushsubscriptionchange`; tocar na notificação foca/abre a PWA.

- Quando uma rotina/lembrete vence e não há WebSocket entregando, o servidor manda Web Push e só
  então marca a rotina como executada; o mesmo vale para o aviso de habilidade de risco agendada.
  Com a proatividade ligada, retomadas/check-ins também podem chegar por push.
- Avisos entregues só por push ficam marcados como não vistos para o app; ao reconectar, aparece
  “Enquanto você estava fora: …” e o histórico fica visível na tela de notificações.
- Assinaturas expiradas (`404`/`410`) são removidas automaticamente. `GET /api/push/status`,
  `POST /api/push/subscribe`, `POST /api/push/unsubscribe`, `POST /api/push/test`,
  `DELETE /api/push/subscriptions/{id}` e `GET /api/notifications`.
- Requer HTTPS confiável no aparelho; no Android Chrome funciona com a PWA instalada (ou aba),
  no iPhone/iPad exige iOS 16.4+ com “Adicionar à Tela de Início”. O PC/servidor precisa estar ligado
  e o serviço de push (Google/Apple/Mozilla) acessível pela internet; a notificação usa o som do
  sistema e não toca a voz da Miko em segundo plano (ao abrir, a PWA volta ao chat/voz).
- `requirements.txt` inclui `pywebpush`/`cryptography`; sem elas o status mostra o motivo e o app
  continua funcionando normalmente sem push.

**Solução de problemas**

- Celular não abre: confira o IP, o perfil da rede e o firewall; o servidor precisa estar em `0.0.0.0`.
- Rede **Pública**: o setup não cria as regras sem `-AllowPublic`; o ideal é mudar para Privada.
- `miko.local` não resolve: confira UDP 5353 no firewall; no Android, use o fallback pelo IP.
- Aviso de certificado: instale o `rootCA.pem` e confirme a confiança no Android/iPhone.
- Voz/câmera não aparecem: confira se está em `https://`, não `http://`.
- IP mudou: com `miko.local` não precisa fazer nada; para o fallback por IP, reinicie o servidor.
- Para desligar: `scripts\network-off.ps1` (revoga os aparelhos) e reinicie o servidor.

Rotas novas: `GET /api/auth/status`, `POST /api/auth/pair`, `POST /api/auth/logout`,
`GET /api/network`, `POST /api/network/pairing`, `GET /api/network/qr`,
`DELETE /api/network/devices/{id}`, `POST /api/network/revoke-all`, `POST /api/network/config`,
`GET /api/ping`.

### Base local (~5 GB)

Para conversar **sem internet**, a Miko usa modelos pequenos rodando na sua máquina. Tudo é
opcional e cabe em ~2,7 GB no perfil padrão:

| Perfil | Chat (Ollama) | Voz → texto | Voz offline | Busca semântica | Total |
|---|---|---|---|---|---|
| **leve** (padrão) | qwen2.5:3b ≈ 1,9 GB | whisper small ≈ 0,48 GB | Helena ≈ 0,09 GB | e5-small ≈ 0,12 GB | **≈ 2,7 GB** |
| **qualidade** | qwen2.5:7b ≈ 4,7 GB | whisper base ≈ 0,15 GB | Helena ≈ 0,09 GB | e5-small ≈ 0,12 GB | **≈ 5,1 GB** |

Extras opcionais ficam fora do perfil: **visão local** — Qwen 3.5 4B (~3,3 GB, GPU) ou
Moondream (~1,7 GB, leve) — é instalada com `-Only vision-qwen35` / `-Only vision` ou pelo
painel de câmera.

Instalação guiada (também disponível em **Configurações → Base local**):

```powershell
.\scripts\setup-local.ps1 -Profile leve            # baixa tudo do perfil
.\scripts\setup-local.ps1 -Profile leve -DryRun    # só mostra o plano
.\scripts\setup-local.ps1 -Only embeddings          # um item específico
.\scripts\setup-local.ps1 -Remove                   # libera espaço
```

O instalador:
- checa espaço em disco e é **idempotente** (rodar de novo continua de onde parou);
- detecta o [Ollama](https://ollama.com/download) e, com `-InstallOllama` (ou confirmação na
  interface), tenta instalar via `winget`. Sem winget, mostra o link oficial e **continua** baixando
  a voz e os embeddings;
- inicia o Ollama em segundo plano e baixa o modelo do perfil;
- instala o Piper (`piper-tts==1.8.0`) e a voz offline Helena (pt-BR, MIT);
- deixa o log em `data/local-setup.log`.

Na interface, o painel mostra modelos instalados, tamanho, progresso, botão **Aquecer modelo**
(carrega na memória para a primeira resposta não demorar) e **Liberar espaço**. O topo exibe
`via nuvem` ou `via ollama` conforme quem respondeu o último turno.

> **Primeira resposta:** o Ollama precisa carregar o modelo na memória (pode levar dezenas de
> segundos em CPU; se houver GPU compatível, ele usa sozinho). Depois disso o modelo fica residente
> por 30 minutos e as respostas saem em poucos segundos. O botão **Aquecer modelo** faz esse
> carregamento na hora que você quiser.

**Ordem dos cérebros:** `cloud → ollama → local`. Se a nuvem falhar antes do primeiro token (sem
internet, sem crédito, chave inválida), a Miko passa para o Ollama automaticamente e fica 60 s sem
tentar a nuvem (evita esperas repetidas). Se nenhum dos dois responder, entra o modo determinístico
com memória, aprendizados e ferramentas — o mesmo do botão **Modo local**.

**Busca semântica:** além do FTS5, os aprendizados e fatos ganham vetores (fastembed, ONNX, sem
PyTorch) guardados em `data/embeddings.db`. Isso encontra paráfrases como “cafezinho” → “gosta de
café”. O recall é conservador (só o topo do ranking entra no prompt) e cai para o FTS5 se o modelo
não estiver baixado. Para reindexar: `POST /api/embeddings/rebuild`.

**Privacidade:** nada disso sai da máquina. O download usa apenas os endereços oficiais do Ollama e
do Hugging Face; depois disso, chat, voz e busca funcionam em modo avião.

> **RAM:** o perfil leve roda bem com 8 GB. O 7B pede ~16 GB e mais RAM livre; a interface avisa
> quando a nuvem está em espera. Modelos 3B são mais simples que a nuvem — a persona fica um pouco
> menos elaborada, mas memória, arquivos e aprendizados continuam iguais.

### Avatar Live2D

O runtime já está instalado em `ui/vendor/` (Cubism Core oficial + PixiJS + pixi-live2d-display),
e `live2d.js` usa esses arquivos locais, caindo para CDN só se faltarem.

O avatar é configurado em **Configurações → Avatar**, sem reiniciar o servidor:

- **Modelo:** avatar embutido ou qualquer modelo instalado em `ui/models`;
- **Zoom, posição vertical e horizontal:** aplicam ao vivo;
- **Enquadrar rosto:** usa o preset do modelo (padrão: cabeça/ombros);
- **Testar boca / Testar expressões:** mostra o que o modelo oferece;
- **Aplicar avatar:** salva em `settings.json`.

O **Haru** fica em `ui/models/Haru/` (~3 MB, fora do git) e o preset dele já vem ajustado
(`zoom 1.6`, `offset_y 0.12`). O `fit()` usa a **caixa real do conteúdo** do modelo (não o
canvas vazio) e ancora o topo no modo rosto; o mesmo preset funciona no PC e no celular.
O corpo inteiro continua disponível baixando o zoom para `1.0`.

A boca é detectada pelo grupo `LipSync` do `.model3.json`, com fallback para
`ParamMouthOpenY`; `avatar.mouth_gain` controla a intensidade. As expressões usam o mapa de
`config/avatars.json` (ou um `avatar.json` na pasta do modelo) e, sem mapa, caem na ordem das
expressões do modelo. O `pixi-live2d-display` indexa expressões por número, então o
`live2d.js` converte nome → índice. O Mao usa `ParamA` na boca; o Hiyori não tem expressões,
só motions.

**Modelos recomendados** (o app baixa do site oficial, com aceite dos termos):

| Modelo | Download | Runtime | Fonte |
|---|---|---|---|
| Haru | já incluso localmente | ~3 MB | https://www.live2d.com/en/learn/sample/ |
| Hiyori Momose | ~46 MB (Pro/Free) | ~5 MB | https://www.live2d.com/en/learn/sample/momose-hiyori/ |
| Niziiro Mao | ~77 MB | ~9 MB | https://www.live2d.com/en/learn/sample/niziiro-mao/ |

Em **Configurações → Avatar**, cada modelo recomendado tem **Baixar** (ou **Reinstalar**).
O modal mostra licença e termos oficiais, exige o aceite e, no Hiyori, deixa escolher
**Pro** (2 texturas, mais motions) ou **Free**. O instalador:

1. baixa o ZIP oficial;
2. extrai só a pasta `runtime/` (o `.cmo3` de editor fica de fora);
3. valida o `.model3.json`, texturas, motions e expressões;
4. grava `avatar.json` e o `ReadMe.txt` oficial;
5. instala em `ui/models/<pasta>` e atualiza a lista.

O download é feito **no PC** e as modelos continuam fora do git. Para adicionar um modelo
manualmente: copie a pasta (com `.model3.json`, `.moc3` e texturas) e abra
**Configurações → Avatar → Atualizar lista**. Opcionalmente, crie
`ui/models/SeuModelo/avatar.json` para sobrescrever nome, licença, preset e expressões:

```json
{
  "name": "Meu modelo",
  "license": "licença do modelo",
  "source": "https://...",
  "focus": { "zoom": 1.6, "offset_y": 0.12 },
  "expressions": { "happy": "f01", "sad": "f03" }
}
```

APIs: `GET /api/avatars` (instalados + recomendados), `POST /api/avatar` (salva modelo e
enquadramento), `POST /api/avatars/install` + `GET /api/avatars/job` (instalação com progresso).
O catálogo fica em `config/avatars.json`; os arquivos dos modelos **nunca** vão para o git.

Se o modelo não carregar, a página mostra o aviso e usa o avatar canvas embutido. Abra o console
do navegador e veja `window.__mikoLive2D` (`status: "ready"` ou `"error"` com o motivo).

A boca só se move quando há **áudio do TTS tocando**: enquanto o texto está chegando o avatar fica
em “pensando”, e nos intervalos entre frases a boca fecha. O nível vem da amplitude real do áudio,
aplicado depois das animações do Live2D para nenhuma motion abrir a boca sozinha.

As **expressões também seguem o relógio da voz** (não o streaming do texto): o servidor detecta uma
emoção leve por frase (`neutral`, `happy`, `sad`, `angry`, `surprised`, `thinking`, `relaxed`) em
`app/emotion.py` e envia `seq` + `emotion` junto de cada `audio`; o cliente guarda os metadados na
fila do `VoicePlayer` e aplica a expressão no início real de cada áudio, resetando ao terminar a
fila. O estado `thinking` é só pose/presença — não troca a cara durante o texto. Sem TTS (só texto
ou falha), a expressão da última frase aparece por alguns segundos como fallback. O avatar embutido
recebe a mesma separação (`setPresence` para pose, `setEmotion` para rosto).

### Modo música ambiente (local, sem tokens)

Em **Configurações → Música** existe um switch opt-in **“Modo música ambiente”** (desligado por
padrão, salvo no `localStorage` do aparelho). O áudio é reduzido para PCM 16 kHz mono em blocos de
250 ms e enviado só pelo WebSocket local para o servidor da Miko. **Nada é gravado nem enviado para
a nuvem**, e nenhuma chamada de LLM/tokens é feita — a análise é 100% DSP local com NumPy
(`app/music.py`).

- **Fonte do áudio:**
  - **Áudio do PC (sistema/aba)** — padrão em desktop Chrome/Edge: usa `getDisplayMedia` e pede para
    escolher uma tela/aba e marcar **“Compartilhar áudio”**. Captura a música tocada pelo próprio PC
    mesmo em fone, sem ruído da sala; a faixa de vídeo de 1 fps só é mantida viva (nunca anexada à
    página) e apenas o áudio é analisado. No seletor, prefira **Tela inteira** ou uma **Aba** —
    janelas isoladas às vezes não oferecem a caixa de áudio. Se o áudio do sistema continuar em
    segundo plano, a captura permanece ativa enquanto o usuário não parar o compartilhamento no
    navegador. Exige novo clique a cada carregamento da página.
  - **Microfone (ambiente)** — celular ou caixas externas: captura crua sem echo/noise/AGC do
    navegador (para não degradar música); solta o microfone quando a aba fica oculta e reabre ao
    voltar, com permissão HTTPS/pareamento já existente.
- **Ciclo de vida da captura:** o `AudioContext` é criado e retomado **sincronamente dentro do
  gesto do usuário**, antes de qualquer `await` do seletor/permissão (senão Chrome/Edge pode deixá-lo
  `suspended` e nenhum bloco chegar). O sucesso só é anunciado depois do primeiro bloco PCM real;
  estado suspenso/sem blocos aparece na hora com botão **Retomar captura** (também retoma ao clicar
  na página) e eventos `mute`/`ended` da faixa são tratados.
- **Diagnóstico visível (Configurações → Música e indicador no palco):**
  - Captura (fonte, `contexto running/suspended`, faixa viva/muda, AudioWorklet/ScriptProcessor),
    Frames (total, taxa ≈4/s, idade do último bloco) e RMS local do último bloco;
  - Detector: BPM bruto/ativo, confiança, alinhamento, ativo/inativo e, quando inativo, motivo
    (`sinal baixo`, `confiança baixa`, `batida irregular`, `som com pausas`, `confirmando…`) com os
    limiares de energia/confiança/alinhamento;
  - botão **Testar captura por 5 s** mede só amplitude/frames localmente (sem enviar áudio) e diz
    se o áudio está chegando ou se é quase silêncio/não chegou;
  - botão **Testar com arquivo…** (com o modo música desligado) decodifica um WAV/MP3/OGG/M4A
    local no próprio navegador por até 20 s, alimenta o mesmo detector via WS local e informa BPM,
    humor/confiança/motivo — nada sai da máquina;
  - indicador discreto no rodapé do palco/PiP com `🎧/🎙 BPM · confiança%`, `ouvindo…`, `pausado` ou
    `⚠ captura`.
- **Detector v2** (`app/music.py`, calibrado para música densa/roque):
  - fluxo de energia logarítmica por bandas (grave/médio/agudo, mais peso em bumbo/baixo) e
    envelope com subtração de média móvel (~0,15 s) para destacar ataques;
  - autocorrelação (1×/2×/3×) + prior de tempo em 50–200 BPM (passo de 0,5 BPM) e **concentração de
    fase** dos onsets para desambiguar metade/dobro e 2/3–3/2, com candidatos de oitava avaliados;
  - BPM suavizado por mediana e beat tracker por fase (emite `beat`/`beat_phase`); o avatar usa a
    fase do beat para balançar sincronizado;
  - histerese de ~2 s para entrar e ~3,5 s de sinal ruim para sair; “sustain” de energia evita
    confundir fala/som com pausas com música contínua, e batidas muito claras entram mesmo picadas;
    confiança/energia/brilho; ignora silêncio, ruído e fala sintética.
- Humor local: músicas rápidas/energéticas viram `happy`; lentas/suaves, `relaxed`.
- Protocolo WS: cliente envia `music_audio` (`pcm`, `seq`, `sensitivity`) ou `music_stop`; servidor
  responde `music_state` (`active`, `bpm`, `energy`, `confidence`, `mood`, `beat`, `beat_phase`,
  `frames_received` e `debug` com `rms`, `raw_bpm`, `confidence`, `alignment`, `sustain`,
  `condition`, `reason`, `gates`, `frames`). O detector vive só na memória da conexão; ao
  desconectar, é descartado.
- O avatar (Live2D e canvas embutido) ganha `setMusic` e compartilha o maestro
  `ui/music-dance.js`: até ~98 BPM balança a cada tempo; a partir de ~102 BPM usa **half-time**
  (um balanço completo a cada 2 tempos — em 120 BPM vira 60 ciclos/min, 1 ciclo por segundo;
  128 → 64; 140 → 70; 170 → 85 com amplitude reduzida). A fase local avança continuamente com
  correção suave na `beat_phase` do servidor (sem saltos a cada bloco de 250 ms), com camadas de
  balanço do corpo, pulso curto de batida com ataque/queda e acento aproximado a cada 4 tempos.
  `resolveExpression` centraliza a prioridade facial: fala/TTS e emoção de voz sempre vencem a
  expressão de música (inclusive `talking` com emoção `neutral`, que zera blush/sorriso/
  sobrancelha/olhos de música e mantém a boca só no lipsync); a expressão de música volta depois
  que a fala termina, se a música ainda estiver ativa. `musicInfo()` expõe `danceBpm`, `divisor`,
  `phase`, `sway`, `pulse`, `accent`, `expression` e `musicFaceWeight` para inspeção. Sem expressão
  mapeada no modelo, só o balanço acontece.
- A captura pausa automaticamente enquanto a Miko fala/está ocupada, durante gravação de voz ou
  modo tempo-real; sensibilidade baixa/média/alta.
- No celular, o microfone exige HTTPS/pareamento e só funciona com a PWA em primeiro plano; não
  há identificação de nome da música (nada de Shazam/nuvem). Benchmark opcional em WAVs locais:
  `python scripts\bench_music.py musica.wav --expected 120` (não grava nem envia áudio).

### Desktop pet em PiP (Chrome/Edge desktop)

Em navegadores com **Document Picture-in-Picture** (Chrome/Edge no desktop, em contexto seguro), o
botão 🐾 na barra superior ou **Configurações → Avatar → Abrir pet flutuante (PiP)** abre a Miko
numa janela flutuante sempre no topo — sem Electron/Tauri e sem runtime novo.

- O canvas do avatar é **movido** para a janela PiP e devolvido ao palco original ao fechar; o
  mesmo avatar (Live2D ou canvas embutido) continua com voz, lipsync, expressões sincronizadas,
  modo música (balanço/expressão) e estado de conexão, sem recarregar o modelo.
- Live2D e avatar embutido ganharam `refreshSize()`/observação de tamanho do próprio canvas, então
  redimensionar a janela PiP reencaixa o modelo sem quebrar o enquadramento/zoom.
- A janela PiP tem fundo próprio, barra discreta com estado (`Miko · pronta · 🎵 120 BPM`) e o
  palco original mostra “Pet na janela flutuante” com botão **Focar pet**; aplicar outro avatar
  fecha o PiP antes de recriar o canvas.
- Limitação: Document PiP não existe em celulares/iOS nem em todos os navegadores — nesses casos
  o botão fica oculto. Se o uso no desktop crescer, um wrapper nativo (Tauri/Electron) fica como
  evolução futura; não é necessário para o MVP.

> **Licenças dos modelos:** o código deste projeto é MIT, mas cada modelo Live2D tem sua licença.
> **Haru** é material oficial da Live2D (Free Material License), incluído apenas para demonstração
> local. **Amika/MekaHime** é licença de uso pessoal (18+, sem redistribuição) — se você aceitar os
> termos, baixe por sua conta; este projeto não distribui nenhum asset deles. `ui/models/` e
> `ui/vendor/` estão no `.gitignore` justamente para evitar redistribuição acidental.

## Arquitetura

```
navegador ──WS /ws──► FastAPI (1 processo)
   │                    ├─ prompt.py   persona + memória + aprendizados + histórico
   │                    ├─ llm.py      streaming (OpenRouter/Ollama/OpenAI)
   │                    ├─ brain.py    cadeia nuvem → Ollama → determinístico
   │                    ├─ style.py    personalidade (tom, tamanho, emojis, voz)
   │                    ├─ vision.py   Moondream local → legenda → chat
   │                    ├─ tools/      registro de ferramentas + permissões + confirmação
   │                    ├─ agent/      planejador + loop de ferramentas
   │                    ├─ routines.py lembretes/hábitos + agendador
   │                    ├─ proactive.py proatividade opt-in (silêncio, limite, assuntos em aberto)
   │                    ├─ push.py      Web Push/VAPID, assinaturas, histórico e outbox
   │                    ├─ emotion.py  emoção leve pt-BR por frase (expressão sincronizada ao áudio)
   │                    ├─ music.py    detecção local de música ambiente (DSP/NumPy, BPM e humor)
   │                    ├─ skills/     habilidades declarativas: modelo, store, runner e validação
   │                    ├─ audit.py    auditoria de ferramentas (SQLite)
   │                    ├─ backups.py  backups de arquivos sobrescritos
   │                    ├─ local_mode.py  intenções de arquivo/aprendizado sem LLM
   │                    ├─ tts.py      frase → áudio (edge → Piper → Kokoro → SAPI) → cache
   │                    ├─ memory.py   SQLite + FTS5 + fatos
   │                    ├─ learning.py SQLite + FTS5 de preferências/estilo
   │                    ├─ embeddings.py  vetores ONNX + recall híbrido
   │                    ├─ local_models.py  status/instalação da base local
   │                    ├─ files.py    texto/CSV/XLSX/PDF/DOCX/áudio (sandbox)
   │                    ├─ usage.py    contador de tokens/custo por dia
   │                    ├─ stt.py      faster-whisper opcional
   │                    └─ visão       quadro JPEG → modelo multimodal (sob demanda)
   ├─ Web Speech API (STT no navegador)
   ├─ getUserMedia (câmera, quadro JPEG sob demanda)
   ├─ WebAudio (playback + amplitude p/ lip-sync)
   └─ canvas / Live2D (avatar)
```

Um turno: fala → transcrição → `user_text` no WS → memória recuperada → LLM em streaming →
cada frase completa vira áudio → o navegador toca em fila e move a boca. Se você falar de novo,
o turno anterior é interrompido (barge-in).

No modo câmera: o botão 👁 (ou o assistente em tempo real) captura um quadro e manda `look` no
WS; o servidor anexa a imagem ao último turno (ou cria um turno proativo), chama o modelo de
visão e responde normalmente — ou devolve `vision_skip` quando decide ficar em silêncio.

### Estrutura

```
app/
  main.py      FastAPI, WebSocket, rotas
  config.py    settings.json + .env
  llm.py       provedores de LLM
  memory.py    SQLite/FTS5, fatos
  learning.py  aprendizados (SQLite/FTS5) e captura heurística
  style.py     personalidade (tom, tamanho, emojis, voz) e prévia
  vision.py    visão local: Moondream descreve/lista objetos; OCR e modos da câmera
  tools/       registro de ferramentas locais, schemas e permissões
  agent/       planejador (tools/JSON) e loop de execução
  routines.py  lembretes, rotinas diárias/intervalo e gatilhos por frase
  skills/      habilidades declarativas (JSON versionado, dry-run, confirmação)
  ocr.py       RapidOCR compartilhado (PDFs, arquivos e câmera)
  embeddings.py  busca semântica local (fastembed + SQLite) e recall híbrido
  brain.py     cadeia nuvem → Ollama → determinístico
  local_models.py  status, instalador e remoção da base local
  files.py     leitura/escrita sandbox de texto, CSV, XLSX, PDF, DOCX e áudio
  local_mode.py  intenções locais e respostas sem LLM
  network.py   acesso LAN, HTTPS, pareamento, cookies e Host/Origin
  mdns.py      anúncio de miko.local e atualização do IP
  certs.py     renovação da folha mkcert para o IP atual
  avatars.py   catálogo e descoberta de modelos Live2D em ui/models
  home/        casa inteligente local
    registry.py  SQLite: aparelhos, apelidos, cenas e auditoria
    adapters/http.py  Shelly, Tasmota, HTTP genérico e simulador
    adapters/mqtt.py  MQTT local opcional (paho-mqtt), state topics e comandos fixos
    adapters/kasa.py  Kasa/Tapo local opcional (python-kasa), credenciais e brilho
    adapters/ble.py   Bluetooth LE opcional (bleak), allowlist de UUIDs e GATT genérico
    discovery.py  descoberta SSDP/UPnP, Kasa/Tapo, BLE e mDNS de brokers MQTT
    intents.py   comandos em português (determinísticos)
    service.py   permissões, confirmação, execução e auditoria
    adapters/firetv.py  Fire TV local via ADB (mídia, apps allowlist, status)
  alexa.py     Echo/Alexa (AlexaPy na nuvem opt-in e ponte local Hue)
  local_hue.py ponte Hue emulada local (SSDP + API HTTP) para o Echo controlar a casa
  gaming/      Modo Gaming: serviço, protocolo, ponte local 127.0.0.1, jogo fake e auditoria
  prompt.py    montagem do prompt
  tts.py       síntese de voz + cache
  usage.py     contador de tokens e custo
  stt.py       faster-whisper (opcional)
  audio.py     limpeza de texto e divisão em frases
gaming/
  minecraft-fabric/  mod Fabric Java 1.21.1 (fake player via Carpet) + README
ui/
  index.html, app.js, gaming.js, avatar.js, camera.js, handsfree.js, library.js,
  home.js, network.js, style.js, style.css, live2d.js, music.js,
  manifest.webmanifest, sw.js, icons/
config/
  settings.example.json, local-models.json, avatars.json, persona.md
scripts/
  setup.ps1, setup-local.ps1, sapi_tts.ps1, fake_device.py, fake_mqtt_broker.py, alexa_login.py,
  firetv_pair.py, network-setup.ps1, network-off.ps1, serve-ca.ps1,
  bench_vision.py, bench_tts_heavy.py, bench_tts_qwen.py, audition_kokoro_voices.py,
  build_miko_icons.py,
  start.ps1, start-background.ps1, stop.ps1
tests/
```

## Limitações conhecidas (MVP)

- A visão é **amostragem**, não vídeo contínuo: um quadro JPEG a cada `interval` segundos.
  A visão local usa Moondream (~1,7 GB, leve, contexto 2K e inglês) ou Qwen 3.5 4B (~3,3 GB,
  GPU/6 GB, melhor em PT-BR/OCR); o Moondream recebe prompts curtos em inglês e o chat responde
  em português. O OCR é local (RapidOCR) e funciona melhor em texto impresso nítido; manuscrito,
  reflexo e baixa luz ainda erram. A lista de objetos é aproximada e ainda não tem caixas.
  O quality gate recusa frames escuros/desfocados e pede outra foto; no celular, a câmera
  traseira é o padrão (frontal para selfie, com botão de troca).
- Casa inteligente cobre **Wi-Fi HTTP** (Shelly/Tasmota/genérico), **MQTT local** (cliente
  `paho-mqtt` opcional), **Kasa/Tapo local** (`python-kasa` opcional), **Bluetooth LE**
  (`bleak` opcional com allowlist de UUIDs), simulador e descoberta SSDP/UPnP + mDNS de brokers
  MQTT + Kasa/Tapo + BLE. A descoberta não cadastra sozinha; os tópicos MQTT e as características
  GATT BLE de cada aparelho ainda são configurados manualmente e a Kasa/Tapo depende dos modelos
  suportados pelo `python-kasa`. O BLE lê o status sob demanda (sem monitoramento contínuo) e
  depende do adaptador Bluetooth do PC. Sensores e automações ficam para as próximas fases.
- Modo Gaming tem uma ponte local **só loopback** (`127.0.0.1`, token obrigatório) e só executa
  ações declaradas pelo próprio jogo (allowlist) respeitando o modo da sessão. Ações de risco
  médio/alto pedem confirmação; `stop`/Parar tudo funcionam sempre. O fake player do Minecraft
  depende do **Carpet Mod** e o movimento é simples (sem pathfinding avançado; pode ficar preso em
  obstáculos). O mod Fabric é separado do core Python e não é baixado nem embutido pelo app. As
  fases de emuladores (Snes9x-rr/Project64) e The Sims 4 ainda serão implementadas.
- Echo/Alexa tem dois caminhos: a **ponte local Hue emulada** (SSDP + HTTP na rede local, sem
  dependências extras, expõe só luzes/tomadas marcadas e só `on`/`off`/`brightness`; Echo mais
  novos exigem porta 80 e o firewall precisa liberar TCP 80/UDP 1900) e o conector **opt-in na
  nuvem via AlexaPy** (não oficial, precisa de internet e conta Amazon; pode quebrar se a Amazon
  mudar a API). A ponte local não faz o Echo falar/executar rotinas; isso é só na nuvem. Não há
  ponte Matter nativa nesta fase (exigiria SDK C++/Node pesado); a emulação Hue é o caminho local
  leve suportado pelo Echo.
- Fire TV Stick Lite usa **ADB local** (exige Depuração ADB aceita na TV e `adb-shell`); volume/ligação
  da TV dependem de CEC/IR e o status do app atual é melhor esforço em alguns apps.
- Acesso pelo celular exige **HTTPS com certificado local** para voz/câmera ao vivo. Em HTTP,
  texto/TTS/casa funcionam, mas o app oferece apenas envio de áudio/foto pelo sistema.
- O certificado é renovado no startup para o IP atual usando a mesma CA; `miko.local` é
  anunciado por mDNS e continua válido quando o IP muda. Se o IP mudar com o servidor rodando,
  use `miko.local` ou reinicie para atualizar o fallback por IP. Em Android, se `.local` não
  resolver, use o fallback pelo IP.
- Sem Discord/Telegram, sem agentes/MCP externos (roadmap abaixo).
- Habilidades declarativas não executam código nem acessam a rede; passos com efeito colateral
  pedem confirmação no chat/UI e não rodam sozinhos pelo agendador nesta fase.
- O agente de ferramentas é **somente leitura por padrão**. `write` (escrita/lixeira só no
  `workspace`) e `home` (casa) são opt-in na UI; toda ação de risco pede confirmação e fica na
  auditoria. Pastas pessoais e execução de código ficam para a fase futura. O planejador depende
  de um modelo que saiba usar tools ou devolver JSON; em modelos locais pequenos, o roteador
  determinístico continua sendo a rede de segurança.
- Memória usa FTS5 + busca semântica opcional (e5-small); embeddings continuam leves, sem PyTorch.
- Modelos locais pequenos (7–8B) perdem um pouco da persona; para qualidade máxima use nuvem.
- A Web Speech API depende do navegador/rede; para offline total use faster-whisper.
- Voz offline: o projeto fixa **piper-tts 1.8.0**, a última versão com acentos corretos no
  Windows. O 1.9.x troca letras acentuadas por `?` no phonemizer embutido. Se o caminho do
  projeto tiver caracteres não-ASCII (ex.: `Projeto Padrão`), a Miko copia o espeak-ng para um
  diretório ASCII automaticamente. O SAPI fica como reserva.
- TTS pesado (F5-TTS e Qwen3-TTS 0.6B) foi testado só como benchmark em venv isolado: na
  GTX 1660 Ti o Qwen3-TTS usa ~5,6 GB em `fp32` com RTF ~2,8 (e `fp16` falha na Turing) e o
  F5 usa ~1,4 GB com RTF ~1,5. O runtime continua com Kokoro/Piper/edge/SAPI.
- A edição de planilhas no painel cobre até 200 linhas × 30 colunas; acima disso o arquivo abre
  só para leitura. Fórmulas são salvas como valores e macros `.xlsm` não são editáveis.
- O OCR roda em CPU e é limitado a `files.max_ocr_pages` páginas por PDF (padrão 8).

## Roadmap

- [x] Câmera opcional + assistente em tempo real (objetos, aparência e expressões)
- [x] Ferramentas locais de arquivo (texto, CSV, XLSX, PDF, DOCX, áudio)
- [x] Ferramentas com planejador (arquivos, memória e hora) e rotinas/lembretes
- [x] Confirmação de ações de risco, auditoria, backup/lixeira e ferramentas de escrita/casa
- [x] Habilidades declarativas (receitas) com dry-run, versões, proposta da Miko e UI
- [x] Edição de planilhas, waveform de áudio, lixeira e OCR no painel
- [x] Aprendizado de preferências/estilo + modo local sem LLM
- [x] Base local com instalador (Ollama + STT + embeddings) e recall híbrido
- [x] Personalidade adaptativa (tom, tamanho, emojis, apelido e ritmo da voz)
- [x] Memória de relacionamento (notas, resumos) e proatividade opt-in
- [x] Expressões do avatar sincronizadas com o áudio da fala
- [x] Voz offline (Piper/Helena) com fallback automático do edge-tts
- [x] Voz local expressiva (Kokoro) + voz oficial da Miko — Final C (blend de vetores)
- [x] Identidade visual da Miko: ícone oficial/PWA, favicon e paleta roxo/preto/laranja
- [x] Voz offline no Windows (SAPI/Maria) com acentos e pitch naturais
- [x] Visão local com Moondream (descrição → chat), opcional
- [x] Visão local de qualidade com Qwen 3.5 4B (Ollama, `think:false`) + Moondream leve
- [x] Benchmarks em 6 GB: visão (Qwen 3.5 4B vencedor) e TTS pesado (F5-TTS e Qwen3-TTS 0.6B experimentais; Kokoro mantido)
- [x] Câmera: OCR de texto (RapidOCR) e lista de objetos local
- [x] Câmera: traseira padrão, troca frontal/traseira, frame novo e quality gate
- [x] Casa inteligente local - MVP Wi-Fi (Shelly/Tasmota/HTTP + simulador)
- [x] Casa inteligente - MQTT local (paho-mqtt opcional) e descoberta SSDP/UPnP + mDNS de brokers
- [x] Casa inteligente - Kasa/Tapo local (python-kasa opcional) com credenciais por ambiente
- [x] Casa inteligente - Bluetooth LE (bleak opcional) com allowlist de UUIDs e GATT genérico
- [x] Echo Dot / Alexa - conector rápido opt-in via AlexaPy (nuvem)
- [x] Echo local - ponte Hue emulada local (SSDP + HTTP, sem conta/tokens) para o Echo controlar luzes/tomadas expostas
- [x] Casa inteligente - Fire TV Stick Lite via ADB local (mídia, apps allowlist, status, pareamento e controle remoto mobile)
- [x] Acesso pela rede local: HTTPS (mkcert), pareamento, PWA e layout mobile
- [x] Rede: `miko.local` via mDNS e certificado automático por IP
- [x] Notificações em segundo plano via Web Push/VAPID, outbox e histórico na UI
- [x] Resumo rolante da conversa + orçamento de contexto para contextos longos
- [x] Modo música ambiente local (DSP/NumPy, sem tokens) com balanço/expressão no avatar
- [x] Modo música v2: áudio do PC/aba (`getDisplayMedia`), detector robusto e diagnóstico de captura
- [x] Desktop pet em PiP (Chrome/Edge) reaproveitando avatar, expressões e modo música
- [x] Modo Gaming — núcleo local (ponte 127.0.0.1 com token, modos, allowlist, confirmação, auditoria, jogo fake, ferramentas do agente e painel)
- [x] Modo Gaming — Minecraft Java 1.21.1 Fabric com fake player (Carpet) e ações allowlist
- [x] Modo Gaming — Minecraft 0.2: opções in-game (K), skins locais, TTS da Miko no jogo, HUD e automação (culturas, animais, baús vinculados, sono, auto-cuidado/defesa) com A*

### Próximas etapas (ordem sugerida)

- [ ] **Modo Gaming — Super Bomberman (Snes9x-rr Lua)**: bridge Lua + bot P2 (coach/coop)
- [ ] **Modo Gaming — Super Mario Kart (Project64)**: leitura de estado + coach/assists
- [ ] **Modo Gaming — The Sims 4**: mod `.ts4script` (Python 3.7) para narrar e controlar outros Sims da casa

- [ ] **Casa inteligente — sensores e automações** além de cenas simples, com avisos via push
      (incluindo “modo cinema” com luzes + Fire TV).
- [ ] **Casa inteligente — ponte Matter opcional via sidecar (matter.js)** como alternativa
      pesada à ponte Hue local, para quem quiser expor a casa via Matter sem conta/tokens.
- [ ] **Memória/recuperação**: embeddings leves calibrados (tamanho real do cache, reindexação e
      benchmark pt-BR).
- [ ] Kit PNGTuber da Miko em camadas (olhos/boca/expressões) e variações de avatar
- [ ] Discord/Telegram
- [ ] Voz clonada local (Piper treinado ou XTTS)
- [ ] TTS pesado opcional em GPUs maiores (F5-TTS/Qwen3-TTS/XTTS), se a latência e a licença forem aceitáveis
- [ ] **Etapa 8 (futuro) — Assistente de PC estilo JARVIS**: evolução em camadas com opt-in,
      confirmação, auditoria, backup e sem shell livre — diagnóstico/controle seguro do PC (apps
      permitidos, volume/mídia), automação de arquivos/projetos autorizados com diff/preview,
      criação/edição de código com testes/comandos allowlisted em ambiente controlado e, por
      último, agente de PC completo com modo simulação e permissões granulares.

## Como contribuir

Contribuições são bem-vindas: código, testes, documentação, tradução e relatos de bugs.

- Leia o [CONTRIBUTING.md](CONTRIBUTING.md) para ambiente, testes e padrões.
- Use os templates de issue para bugs e ideias.
- Siga o [Código de Conduta](CODE_OF_CONDUCT.md).
- Vulnerabilidades e segredos: veja [SECURITY.md](SECURITY.md) e **não** abra issue pública.

Antes de abrir um PR:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

## Licença

MIT para o código. Assets de terceiros mantêm suas licenças. Os modelos de visão Moondream e
Qwen 3.5 4B são Apache-2.0; os pesos do F5-TTS PT-BR usados só no benchmark
(`firstpixel/F5-TTS-pt-br`) são CC-BY-NC-4.0 (não comerciais) e não são redistribuídos no
repositório. O Qwen3-TTS 0.6B (Apache-2.0) também é usado só nos benchmarks e não é
redistribuído no repositório. Dependências opcionais separadas: `paho-mqtt` (EPL-2.0/EDL-1.0),
`python-kasa` (GPL-3.0-or-later) e `bleak` (MIT) não são embutidas no código MIT; instale-as só
se usar os adaptadores correspondentes e respeite as licenças delas ao redistribuir. O mod Fabric
`gaming/minecraft-fabric` é MIT; Fabric Loader/Fabric API (Apache-2.0) e Carpet Mod (MIT) são
dependências externas que o usuário instala à parte — nenhum jar do Minecraft, Fabric ou Carpet é
distribuído no repositório.
