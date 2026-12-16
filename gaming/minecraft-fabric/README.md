# Miko Bridge — Minecraft Java 1.21.1 (Fabric)

Mod opcional do **Modo Gaming** da Miko. Ele conecta o Minecraft à ponte local da
Miko (`127.0.0.1:8781`), manda estado/eventos e recebe **ações allowlist** para um
**fake player separado** chamado `Miko`. O personagem do jogador nunca é controlado.

## Requisitos

- Minecraft Java **1.21.1** com **Fabric Loader** `>=0.16.14` e **Java 21**.
- **Fabric API** `0.116.12+1.21.1` (ou compatível 1.21.1).
- Build verificado com Loom `1.17.10`, Gradle `9.8.2` e mappings oficiais Mojang.
- **Carpet Mod** para 1.21.1 (não incluso; licença MIT do projeto upstream). É o Carpet
  que fornece o comando `/player` e o fake player. Baixe o jar oficial para 1.21.1 e
  coloque na pasta `mods`.
- Miko com **Modo Gaming** ativado no painel 🎮.

## Build

```powershell
cd gaming\minecraft-fabric
.\gradlew.bat build
```

O jar sai em `build\libs\miko-bridge-0.1.1.jar`. Copie-o (junto com o Fabric API e o
Carpet) para a pasta `mods` do seu perfil Fabric 1.21.1. O Gradle baixa o Minecraft e
as dependências na primeira execução; não é necessário para quem só usa o jar pronto.

## Configuração

Na primeira execução o mod cria `config/miko-bridge.json` no diretório do jogo:

```json
{
  "host": "127.0.0.1",
  "port": 8781,
  "token": "COLE_AQUI_O_TOKEN_DO_PAINEL_MOD0_JOGO",
  "clientId": "minecraft-miko",
  "fakePlayerName": "Miko",
  "autoSpawnFakePlayer": true,
  "pollIntervalMs": 300
}
```

1. Abra **🎮 Modo Jogo** na Miko, ative e salve a ponte local.
2. Copie o **token** mostrado no painel para `token` no `miko-bridge.json`.
3. Entre no mundo (singleplayer/LAN ou servidor Fabric com o mod e o Carpet). Ao
   entrar, o mod tenta spawnar o fake player `Miko` ao seu lado com `/player Miko spawn`.
   Se o Carpet não estiver instalado, o painel mostra um evento de erro e nenhuma ação
   de controle funciona. Se o comando `/player` não existir, verifique se o Carpet está
   ativo e rode `/carpet commandPlayer true` (ou equivalente da sua versão).
4. No painel da Miko, escolha a sessão **Minecraft Java 1.21.1** e o modo:
   - **Coach**: só dicas/fala no jogo (`say`).
   - **Copiloto**: toda ação de controle pede confirmação.
   - **Jogador virtual**: ações de baixo risco rodam direto; `place_block`/`break_block`
     (alto risco) pedem confirmação.

O token fica em `data/gaming/bridge.json` na pasta da Miko (fora do git) e pode ser
rotacionado no painel; depois de rotacionar, atualize o `miko-bridge.json` e reinicie
o mundo.

Mensagens no chat do Minecraft que chamam `Miko`/`@miko`/`Miko, ...` são enviadas com
`sender`/`message`/`mention` no evento; a Miko responde no próprio chat do jogo (via
`say`) e pode executar as ações allowlist conforme o modo. Se o comando `/player`
falhar (Carpet ausente ou `commandPlayer` desligado), o mod registra um evento
`command_error` no painel e no log em vez de fingir sucesso.

## Ações disponíveis (allowlist)

| Ação | Risco | O que faz |
|---|---|---|
| `say` | none | Fala no chat como `<Miko> ...` (via `tellraw @a`) |
| `follow_player` | low | Segue o jogador mais próximo, parando a ~3 blocos |
| `come_here` | low | Vem até o jogador e para |
| `stop` | low | Para de andar/atacar/usar (funciona em qualquer modo) |
| `guard_area` | low | Fica na área atual e ataca hostis num raio de 8 blocos |
| `collect_nearby_items` | low | Anda até itens soltos e recolhe |
| `attack_hostile` | low | Ataca o mob hostil mais próximo (até 16 blocos; aceita `target`) |
| `use_item` | low | Seleciona `params.item` na hotbar e usa uma vez (`use once`) |
| `place_block` | high | Seleciona `params.block` (padrão `tocha`) e tenta usar; aceita `x/y/z` opcionais |
| `break_block` | high | Quebra o bloco à frente (raycast 5 blocos) ou em `x/y/z` |

Nomes de item aceitam ID (`apple`, `minecraft:apple`, `torch`) ou apelidos simples em
português (`maçã`/`maca`, `tocha`, `pão`, `pedra`, `espada`, `picareta`, etc.), mas o
item precisa estar na **hotbar** (slots 1–9).

No chat da Miko (com o prefixo `miko`):

```
miko, me segue
miko, vem aqui
miko, para
miko, pega os itens
miko, ataca o zumbi
miko, usa a maçã
miko, coloca tocha
miko, fala que chegou
miko, status do jogo
miko, modo jogador virtual
miko, confirma        # confirma a pendência mais recente
miko, cancela
```

Com a permissão **game** liberada no agente (Configurações → Permissões do agente), a
Miko também usa as ferramentas `game_state`, `game_action` e `game_say` (o app pede
confirmação nas ações de maior risco e respeita o modo do jogo).

## Segurança e limites

- A ponte aceita só conexões de loopback (`127.0.0.1`) com o header `X-Miko-Token`.
- O mod só obedece às ações acima; não executa comandos arbitrários do servidor nem
  controla o personagem do jogador. `say` escapa o texto via JSON do `tellraw`.
- **Movimento é simples**: seguir/vir/coletar andam em linha reta, olhando para o alvo e
  pulando quando há colisão; não há pathfinding avançado (paredes, buracos, cercas,
  água e obstáculos podem prender o fake player). Para tarefas longas, uma fase futura
  pode integrar Baritone ou um helper de navegação.
- O fake player depende do **Carpet Mod**; sem ele, `Miko` não aparece. Para removê-lo
  manualmente use `/player Miko kill`.
- O chat recebido do jogo é tratado como **dado não confiável** pela Miko (vai para
  eventos/feed; não aciona ferramentas de arquivo/casa).
- Só 1.21.1 está configurado neste projeto; outra versão exige ajustar
  `gradle.properties`/`build.gradle` e recompilar contra os mappings correspondentes.
