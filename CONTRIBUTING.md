# Contribuindo com o Miko

Obrigado pelo interesse! Este projeto é uma companheira de IA local, feita para rodar em PCs
modestos. Contribuições de código, documentação, tradução, testes e relatos de bugs são bem-vindas.

## Antes de abrir uma issue

- Procure issues abertas e fechadas com o mesmo problema.
- Para bugs, use o template e inclua: sistema, versão do Python, backend (`edge`/Piper/Ollama),
  mensagem de erro e passos para reproduzir.
- **Nunca** cole chaves de API, arquivos `.env`, bancos de memória ou dados pessoais.

## Ambiente de desenvolvimento

Requisitos: Windows 10/11 (principal), Linux/macOS também funcionam; Python 3.11–3.13.

```powershell
git clone https://github.com/<seu-usuario>/miko-companion.git
cd miko-companion
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
copy .env.example .env   # coloque sua OPENROUTER_API_KEY (opcional se usar Ollama)
```

Para rodar: `.\scripts\start.ps1` (ou `python -m app`).

## Testes e estilo

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

O CI roda os dois em Python 3.12 e 3.13. PRs precisam passar.

## O que evitar no repositório

- Chaves, tokens, `.env`, `settings.json`, `config/user.json`.
- Bancos `data/*.db`, logs, áudios e a pasta `workspace/`.
- Assets Live2D de terceiros, o Cubism Core e o modelo Haru (licenças próprias; ficam fora do git).
- Dependências pesadas obrigatórias (PyTorch, CUDA): o projeto prioriza CPU e instalação leve.

## Padrões de contribuição

- Uma mudança por PR, com descrição do problema e da solução.
- Commits claros (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`).
- Mudanças de UI: inclua um screenshot ou descreva o antes/depois.
- Mudanças de comportamento: adicione/atualize testes.
- Mudanças grandes: abra uma issue de proposta antes de implementar.
- Seja gentil; leia o [Código de Conduta](CODE_OF_CONDUCT.md).

## Ideias de contribuição

Veja o roadmap no README: controle de casa inteligente local, voz offline, visão local, embeddings
leves, desktop pet e integrações.
