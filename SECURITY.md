# Segurança

## Versões suportadas

A versão ativa é a `0.1.x` (MVP). Correções de segurança são aplicadas na `main`.

## Como relatar uma vulnerabilidade

**Não abra uma issue pública** para vulnerabilidades ou segredos expostos.

Use a aba **Security → Report a vulnerability** do repositório no GitHub (GitHub Security
Advisories). Se não estiver disponível, entre em contato pelo perfil do mantenedor.

Inclua:

- descrição e impacto;
- passos para reproduzir;
- versão do projeto e do Python;
- sistema operacional e backend usado (edge/Piper/Ollama).

## Chaves de API

- Chaves ficam **apenas** no `.env`, que está no `.gitignore`.
- Nunca cole chaves em issues, PRs, logs, screenshots ou no `settings.json`.
- Se uma chave for exposta acidentalmente, **revogue e gere outra imediatamente** no provedor.
- O servidor escuta em `127.0.0.1` por padrão; não exponha a porta 8780 na internet sem
  autenticação/proxy.

## Escopo

O projeto roda localmente: memória, arquivos, embeddings e áudio ficam na máquina. Ao usar um
provedor em nuvem (OpenRouter/OpenAI), o conteúdo enviado ao modelo segue a política do provedor.
Ferramentas de arquivo são restritas às raízes configuradas em `files.roots`.
