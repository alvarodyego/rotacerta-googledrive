# RotaCerta (versão nuvem, via Google Drive)

Versão paralela e independente do sistema que roda em `og-rotas-motoristas/`.
A diferença: em vez de vigiar uma pasta local sincronizada (que exige o
computador ligado), esta versão consulta a API do Google Drive diretamente
de dentro do **GitHub Actions**, agendado por cron — funciona mesmo com
nenhum computador seu ligado.

**Este projeto não interfere em nada do sistema já publicado.** É um
repositório e um site GitHub Pages totalmente separados.

## Como funciona

```
GitHub Actions (roda na nuvem, a cada 15 min, de graça)
   -> autentica no Google Drive com a conta de servico
   -> lista os arquivos da pasta do Google Drive configurada
   -> se achar um arquivo novo (ou alterado), baixa o conteudo
   -> roda parsing.py + route_optimizer.py + site_generator.py
   -> comita e publica em docs/ (git commit + push, usando o token do Actions)
   -> GitHub Pages atualiza o site sozinho
```

Quando o dia vem em mais de um arquivo (`rastro_rotas_...` e
`rastro_rotas2_...`), as rotas são somadas. Se a mesma parte for enviada de
novo, vale a mais recente.

## Acesso dos motoristas

**Motoristas sem senha:** qualquer pessoa com o link de uma rota consegue ver
nomes de clientes, endereços e a sequência de entrega. Só o painel do
supervisor, a administração e a tela do analista pedem senha, e essa senha é
conferida no navegador: segura o acesso casual, não alguém técnico.

## Excluir e recolocar uma rota

Em `admin.html`, seção "Excluir ou recolocar rotas":

- **Excluir** tira a rota da lista e do link do motorista na hora.
- Ela **não volta sozinha** quando um arquivo novo do mesmo dia é lido.
- **Recolocar** devolve a rota, com os dados do último arquivo processado.
- Para só trocar os dados de uma rota, não precisa excluir: basta o arquivo
  novo do dia.

A marcação fica no Firestore (coleção `ajustes_rotas`, documento
`<data>_excluida_<placa-motorista>`). Ela esconde a rota nas telas; o arquivo
HTML continua no repositório.

## Configuração — passo a passo

### 1. Conta de serviço no Google Cloud (já feito)

1. Projeto criado no [console.cloud.google.com](https://console.cloud.google.com): `rotacertaog`.
2. Google Drive API ativada nesse projeto.
3. Conta de serviço criada: `rotacerta-drive-bot@rotacertaog.iam.gserviceaccount.com`.
4. Chave JSON baixada (guardada localmente, **nunca** commitada neste repositório).
5. Pasta do Google Drive (`UP ROTAS ENTREGA`) compartilhada com o e-mail da
   conta de serviço, como **Leitor**.
6. ID da pasta: `1n7UT7SJrSxUCyaIIlcgQcngSkq6xGpzj`.

Se um dia precisar recriar a chave (perdeu o arquivo, por exemplo): Google
Cloud Console → IAM e admin → Contas de serviço → clique na conta →
aba "Chaves" → "Adicionar chave" → "Criar nova chave" → JSON.

### 2. Criar o repositório no GitHub e ativar o GitHub Pages

Mesmo processo do `og-rotas-motoristas/` original:
1. Criar um repositório novo, público, sem README.
2. `git init && git add . && git commit -m "Primeira versao" && git branch -M main`
3. `git remote add origin <URL do repositorio> && git push -u origin main`
4. Settings → Pages → Deploy from a branch → main → `/docs` → Save.

### 3. Configurar Secrets e Variables no GitHub

No repositório → **Settings** → **Secrets and variables** → **Actions**:

**Secrets** (dados sensíveis, nunca aparecem nos logs):
- `GOOGLE_SERVICE_ACCOUNT_JSON` = conteúdo **inteiro** do arquivo `.json`
  da chave da conta de serviço (abra o arquivo num editor de texto, copie
  tudo, cole aqui).

**Variables** (não sensíveis, aparecem nos logs — aba "Variables" ao lado):
- `GOOGLE_DRIVE_FOLDER_ID` = `1n7UT7SJrSxUCyaIIlcgQcngSkq6xGpzj`
- `ORIGEM_LAT` = `-7.22722092594843`
- `ORIGEM_LON` = `-48.24978544427654`

### 4. Pronto

O workflow (`.github/workflows/publicar.yml`) já está configurado pra
rodar a cada 15 minutos automaticamente, e também pode ser disparado na
mão em **Actions** → **Publicar rotas a partir do Google Drive** → **Run
workflow**.

## Arquivos

- `parsing.py` — mesmo parser do projeto original, com uma função extra
  (`parse_conteudo`) que aceita o texto já em memória (sem precisar de um
  caminho de arquivo local), já que o conteúdo vem direto da API.
- `route_optimizer.py`, `site_generator.py` — cópia do projeto original
  (mesma versão usada em `og-rotas-motoristas/`).
- `google_drive_client.py` — cliente simples do Google Drive API
  (autenticação via conta de serviço, listagem de pasta, download de
  arquivo).
- `googledrive_watch_and_publish.py` — script principal, equivalente ao
  `watch_and_publish.py` original, mas puxando da API em vez de uma pasta
  local. Guarda o estado do que já foi processado em `.drive_state.json`
  (precisa ficar versionado no git, já que o GitHub Actions não mantém
  nada entre execuções a não ser o que está no repositório).
- `.github/workflows/publicar.yml` — o agendamento (cron) que roda tudo.

- `publicar_pedidos.py` — **robô em uso desde 29/12/2026.** Lê os Pedidos e os
  Clientes no SharePoint e refaz os dias que mudaram. O dia corrente entra logo
  no filtro de data, mas só vira a tela inicial às 17h. Estado em
  `.pedidos_state.json`.
- `pedidos_parser.py` — monta as cargas a partir dos Pedidos.
- `sharepoint_client.py` — leitura do SharePoint, sem senha guardada. Usa os
  Secrets `MS_TENANT_ID`, `MS_CLIENT_ID` e `SP_SITE_ID` (identificadores).
- `enviar_confirmacoes.py` — grava na biblioteca **Confirmações de Entrega** do
  SharePoint o que os motoristas marcam, uma linha por pedido, em um arquivo por
  vendedor e mês e em um geral. Leva também o acerto do financeiro
  (data e resultado, calculado pelo retorno dos itens). Só roda com o Secret `SP_LISTA_CONFIRMACOES`
  (identificador da biblioteca).
- `receber_fotos.py` — leva para a mesma biblioteca, em
  `3674/GERAL/FOTOS/<mmaaaa>/`, as fotos que o motorista bate em Devolução e
  em "Voltar depois / Fechado", e apaga do Firestore as que já gravou. A foto sai do celular cifrada
  (`docs/app.js`): a chave pública é `docs/foto-chave.json` e a privada fica só
  na biblioteca (`chave-das-fotos.pem`), criada pelo próprio robô. **Não apague
  essa chave:** as fotos que ainda não chegaram se perderiam.
- `testar_sharepoint.py` — teste manual de leitura; não publica nada.
- Testes: `python -m unittest`.

**Voltar para o Google Drive:** Actions → **Publicar rotas** → Run workflow →
origem `google-drive` (vale só para aquela execução).

## Manutenção

Se `site_generator.py`/`parsing.py`/`route_optimizer.py` forem
atualizados no projeto original (`og-rotas-motoristas/`), copie as
mesmas mudanças pra cá pra manter as duas versões em sincronia — os dois
projetos não compartilham código automaticamente.

## Botões "Avisar o vendedor" e "Avisar o supervisor" (envio pelo motorista)

Depois de marcar Entregue ou Devolução, o motorista vê dois
botões, um para o vendedor do pedido e outro para o supervisor (`SUPERVISOR` em
`site_generator.py`, hoje o 400 para todas as rotas). Cada um abre o
WhatsApp dele com a mensagem pronta; ele só toca em enviar. Não tem custo.

Os telefones **não ficam no site**. Em `admin.html`, seção "Telefones dos
vendedores e do supervisor", o administrativo gera um link; cada motorista abre esse link uma
vez e os números ficam guardados no celular. Sem isso, o botão pede para colar
o link na hora (ou seguir e escolher o contato à mão).

## Telefone do cliente na rota

Ao lado do nome de cada cliente há um botão para ligar, com os números das
colunas `Fone(1)` (CB) e `Fone(2)` (CC) da base de clientes. Número incompleto
ou sem DDD não aparece.

Como o site e este repositório são públicos, os números saem **embaralhados**
(AES-256-GCM, `telefones.py`). A chave fica no arquivo
`LINK TELEFONES DOS CLIENTES.txt`, na raiz da biblioteca restrita Confirmações
de Entrega: é um link que o administrativo manda aos motoristas e cada um abre
uma vez no celular. **Nunca** colocar esse link neste repositório ou em issue.

Para trocar a chave (celular perdido, motorista que saiu), apague o arquivo: o
robô cria outro na próxima execução e refaz as rotas recentes. Mande o link
novo aos motoristas. As páginas antigas, já publicadas, continuam abrindo com a
chave antiga.

## Aviso automático ao vendedor pelo WhatsApp (desligado até ter a conta da Meta)

`avisar_vendedores.py` avisa o vendedor quando o motorista marca **Devolução**:
uma mensagem por cliente.
Usa a API oficial da Meta, que cobra por mensagem entregue. Limites: 150 por
execução e 500 por dia.

Para ligar:
1. Na conta comercial da Meta, cadastrar um número só para os avisos (não pode
   estar em uso no aplicativo do WhatsApp) e a forma de pagamento.
2. Criar o modelo `aviso_entrega_vendedor`, categoria Utilidade, idioma
   Português (BR), com o texto de `TEXTO_MODELO`, e esperar a aprovação.
3. Preencher `TELEFONES VENDEDORES.csv` (`Vendedor;Nome;Telefone;Receber`) na
   raiz da biblioteca restrita do SharePoint, **nunca neste repositório**. Só
   recebe quem estiver com "Sim": a Meta exige o aceite da pessoa.
4. Cadastrar os Secrets `WHATSAPP_TOKEN` e `WHATSAPP_NUMERO_ID`. A partir daí o
   robô avisa as próximas marcações; o que já estava marcado não gera aviso.

O controle do que já foi avisado fica na mesma biblioteca (`avisos-whatsapp.json`).

Para avisar também as entregas: variável `WHATSAPP_SITUACOES` = `Entregue,Devolução`.
