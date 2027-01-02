# Rota Certa

Rotas dos motoristas da OG, montadas pelos **Pedidos e Clientes do SharePoint**
e publicadas no GitHub Pages. Roda inteiro na nuvem, sem computador ligado.

## Como funciona

```
Despertador (despertador.yml, a cada 10 min, das 5h a meia-noite)
   -> aciona publicar.yml, que roda, nesta ordem:
      1. publicar_pedidos.py      Pedidos + Clientes -> servico das rotas (enviar_rotas.py)
      2. enviar_confirmacoes.py   marcacoes dos motoristas -> SharePoint
      3. receber_fotos.py         fotos do local -> SharePoint
      4. avisar_vendedores.py     WhatsApp automatico (desligado)
```

As marcacoes ficam no Firestore (projeto `rotacertaog`). O Google Drive, origem
antiga, ficou so' de reserva: as secoes abaixo sobre ele valem para esse caso.

Quando o dia vem em mais de um arquivo (`rastro_rotas_...` e
`rastro_rotas2_...`), as rotas são somadas. Se a mesma parte for enviada de
novo, vale a mais recente.

## As rotas só saem depois do login

O site e este repositório são públicos, então **nenhuma página de rota fica
neles**. Desde 01/01/2027 funciona assim, nas três revendas:

- O robô monta as páginas em `paginas/` (fora do git) e `enviar_rotas.py` as
  entrega à função `rotas` do Supabase (`supabase/rotas/`, tabela
  `acesso.paginas`). Em `docs/` só muda a lista dos dias (`manifest.json`).
- `docs/index.html`, `painel.html`, `404.html` etc. são **todos a mesma casca**.
  Ela carrega `docs/porta.js`, que pede a entrada, busca a página do endereço
  aberto e a escreve na tela. Mudou a casca, copie para todas
  (`test_enviar_rotas.py` confere).
- O motorista recebe só a própria rota, já com a troca feita no painel. O 799
  recebe todas as da OLL-3030. Supervisor de vendas: só o painel dele.
- A página fica guardada no aparelho para abrir sem internet, e é apagada quando
  a pessoa sai ou o acesso é bloqueado.
- **Emergência:** desligar a exigência de senha dos motoristas em `senhas.html`
  faz o serviço entregar as telas do motorista sem login.
- As páginas de antes dessa data continuam no histórico do git.
- As marcações (Firestore) seguem com leitura aberta: código, nome do cliente e
  situação. Os painéis do SharePoint dependem disso.

## Revendas

| Revenda | Site | Arquivos |
|---|---|---|
| 3674 Araguaína | `docs/` (o link de sempre) | todos |
| 3675 Guaraí | `docs/guarai/` | PEDIDOS 3675, CLIENTES 3675 |
| 2737 Araguatins | `docs/araguatins/` | PEDIDOS 2737, CLIENTES 2737 |

- O seletor "Revenda", nas listas e nos painéis, vem de `docs/acesso.js`. A
  configuração de cada uma (saída do caminhão, motoristas, supervisor) fica em
  `revendas.py`.
- O supervisor de vendas que entra com código só abre a revenda dele: 100 e 400
  Araguaína, 200 Guaraí, 300 Araguatins.
- Romaneio se repete entre revendas: no Firestore, o dia das outras duas leva o
  código no fim (`2026-12-29_3675`).
- Se Guaraí ou Araguatins falhar, o robô avisa e Araguaína sai normalmente.
- Confirmações, localização dos caminhões e WhatsApp automático no SharePoint
  seguem só com Araguaína. As fotos já vão para a pasta da revenda.

## Senhas e acessos

Cada pessoa tem código, perfil e senha, criados em `docs/senhas.html`, que só o
gestor das senhas abre.

| Perfil | Abre |
|---|---|
| motorista | rotas |
| controlador | rotas, `painel.html` (acompanha, troca motorista e placa, manda aviso) e `vendas.html` |
| supervisor (de vendas) | só `vendas.html`: vê se foi entregue ou não, com o mapa dos clientes; nada de caminhão, nem posição nem situação |
| analista | rotas e tela do analista |
| adm (ADM Geral) | tudo, a partir de `admin.html`; o painel de senhas, só quem é gestor |

- Barra da gestão: controlador, analista e adm têm em todas as telas (painéis,
  lista e rota aberta), embaixo no celular e ao lado no computador, "Todas as
  rotas", "Devoluções", "Voltar depois", "Motorista" e "Painéis", no mesmo dia e
  revenda; o "Voltar" fica no topo do celular e no menu do computador. Vem de `mostrarMenu` em `docs/acesso.js`, por isso vale
  também para os dias antigos. Motorista e supervisor de vendas não a veem.
  "Todas as rotas" abre a lista com as três revendas juntas (`mostrarTodas`), o
  mesmo que "Todas as revendas" no seletor da lista. "Trocar de usuário", no
  menu "Painéis", encerra o acesso e já pede o código e a senha do próximo.
- Duas chaves no painel ligam a exigência: uma para o app dos motoristas, outra
  para painel, analista e administração. **Desligadas**, o motorista entra sem
  senha e a gestão usa a senha antiga, única para todos (tabela
  `acesso.antigas`, só como resumo; vale 12 horas por aba). Ligada a da gestão,
  a antiga não abre mais nada.
- As senhas ficam no Supabase (projeto da ponte dos caminhões, esquema `acesso`),
  só como resumo bcrypt: dá para trocar, não para ler. Quem lê e grava é a função
  `acesso` (`supabase/acesso/`: `index.ts` e `esquema.sql`). `docs/acesso.js` é a
  tela de entrada, comum a todas as páginas.
- Cinco erros seguidos travam o código por 15 minutos naquela internet. O
  motorista fica 180 dias sem digitar de novo, a gestão 7, o painel de senhas
  12 horas. Quem já entrou abre a rota mesmo sem internet.
- Gestor sem senha: criar um convite em `acesso.convites` (resumo SHA-256 de 64
  letras hexadecimais, com validade) e abrir `senhas.html#ativar=<convite>`.

Ao lado ficam **Devoluções** e **Voltar depois**: o que o motorista marcou nas
rotas do dia da tela, nas três revendas, com hora, placa, motorista e romaneio
(só leitura; rota excluída não conta). **Motorista** abre a lista como o
motorista vê, só da revenda da tela.

- A última localização de cada motorista fica na tabela `acesso.localizacao`: só
  lê quem entrou como controlador ou ADM Geral.

### Regras do banco (Firestore)

`firestore.rules` é a cópia do que está publicado no console do Firebase
(Firestore > Regras). Mudou aqui, publique lá.

- Motorista, sem senha: lê, marca e desmarca entregas de dias recentes (16 dias
  para trás, 8 para a frente), manda foto e finaliza a rota.
- Gestão: só com o perfil de controlador, analista ou ADM Geral dá para trocar
  motorista e placa, mudar ordem, mandar aviso e excluir rota. A tela pega o
  perfil na função `banco` (`supabase/banco/`), que troca a sessão do painel por
  um token do Firebase. Ela precisa do Secret `FIREBASE_CONTA` no Supabase.
- Robô: entra com a identidade do GitHub (sem senha guardada) para apagar as
  fotos já gravadas no SharePoint.

**Limite:** enquanto o motorista entrar sem senha, quem tem o link consegue
marcar entrega. **Nunca** guarde senha nem localização no Firestore.

## Finalizar a rota

- **Pelo botão**, no fim da lista de paradas: pede confirmação e só deixa
  finalizar com todas as paradas marcadas ("Voltar depois / Fechado" vale).
- **Sozinha**, quando todas viram Entregue ou Devolução: espera 15 segundos, com
  o botão "Ainda não" para um toque errado.

Depois disso as marcações ficam travadas no celular e o painel mostra o caminhão
em "Disponíveis", na hora, sem esperar a chegada. Com mais de uma rota no dia, só
quando todas terminam. **Reabrir** fica no painel do controlador.

Fica no Firestore, coleção `rotas_finalizadas`, documento `<dia>_<rota>`; os
campos são conferidos em `firestore.rules`. Não vai para o SharePoint.

## Excluir e recolocar uma rota

Em `admin.html`, atrás do botão "Excluir ou recolocar rotas", que fica sempre
fechado para ninguém excluir sem querer e fecha de novo ao sair da tela
("Todas de uma vez" fica em outro botão, dentro dele):

- **Excluir** tira a rota da lista e do link do motorista na hora.
- Ela **não volta sozinha** quando um arquivo novo do mesmo dia é lido.
- **Recolocar** devolve a rota, com os dados do último arquivo processado.
- Para só trocar os dados de uma rota, não precisa excluir: basta o arquivo
  novo do dia.

A marcação fica no Firestore (coleção `ajustes_rotas`, documento
`<data>_excluida_<romaneio>`). Ela esconde a rota nas telas; o arquivo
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

O workflow (`.github/workflows/publicar.yml`) roda sozinho e também pode ser
disparado na mão em **Actions** → **Publicar rotas** → **Run workflow**.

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
  As placas CEV-1234 e XXX-4444 não viram rota. A OLL-3030 só entra com os
  clientes que têm venda (coluna `Ocorr` = 001).
- `sharepoint_client.py` — leitura do SharePoint, sem senha guardada. Usa os
  Secrets `MS_TENANT_ID`, `MS_CLIENT_ID` e `SP_SITE_ID` (identificadores).
- `enviar_paineis.py` — grava no SharePoint as rotas que os painéis de lá mostram.
- `sharepoint/` — monta os painéis para o pacote do sistema de pedidos.
- `enviar_confirmacoes.py` — grava na biblioteca **Confirmações de Entrega** do
  SharePoint o que os motoristas marcam, uma linha por pedido, em um arquivo por
  vendedor e mês e em um geral. Leva também o acerto do financeiro
  (data e resultado, calculado pelo retorno dos itens). Só roda com o Secret `SP_LISTA_CONFIRMACOES`
  (identificador da biblioteca).
- `receber_fotos.py` — leva para a mesma biblioteca, em
  `3674/GERAL/FOTOS/<Mês aaaa>/<dd-mm-aaaa>/` (código, cliente e motorista no nome), as fotos que o motorista bate em Devolução e
  em "Voltar depois / Fechado", e apaga do Firestore as que já gravou. A foto sai do celular cifrada
  (`docs/app.js`): a chave pública é `docs/foto-chave.json` e a privada fica só
  na biblioteca (`chave-das-fotos.pem`), criada pelo próprio robô. **Não apague
  essa chave:** as fotos que ainda não chegaram se perderiam.
- `localizar_caminhoes.py` — grava na mesma biblioteca, em
  `3674/GERAL/LOCALIZACAO/<mmaaaa>/`, a posição de todos os veículos (rastreador
  da Infleet), a cada execução das 5h às 22h. O caminhão em rota sai ligado ao
  romaneio pela placa; o que não tem rota sai sem romaneio e sem motorista.
  Só roda com o Secret `INFLEET_TOKEN` (chave pedida ao suporte da Infleet); para
  desligar, apague o Secret. **Nunca** publique posição no site ou no Firestore,
  que são abertos.
- `registrar_paradas.py` — uma vez por hora, grava em `3674/GERAL/LOCALIZACAO/PARADAS/`
  quanto tempo cada caminhão em rota ficou parado e onde (`PARADAS <mmaaaa>.csv`) e a
  planilha para analisar os motoristas (`RELATORIO MOTORISTAS <mmaaaa>.xlsx`, montada em
  `relatorio_motoristas.py`). O botão **Exportar relatório dos motoristas** (`docs/caminhoes.js`),
  no painel do controlador e no ADM Geral de Araguaína, baixa a planilha com a entrada do
  painel: uma cópia vai para a função `relatorio` do Supabase (`supabase/relatorio/`), que só a
  entrega ao ADM e ao controlador. Nos painéis de dentro do SharePoint, vem do arquivo de lá. Usa o histórico do rastreador; se ele falhar, as posições de
  10 em 10 minutos. Os limites (150 m, 3 min no cliente, 10 min fora) ficam no começo do
  arquivo. A pasta é só da gestão: **nunca** publique esses dados no site, no Firestore ou no log.
- `testar_sharepoint.py` — teste manual de leitura; não publica nada.
- Testes: `python -m unittest`.

**Voltar para o Google Drive:** Actions → **Publicar rotas** → Run workflow →
origem `google-drive` (vale só para aquela execução).

## Manutenção

O `og-rotas-motoristas` é o sistema antigo e não está em uso: não copie nada de
lá para cá. Ao mudar o visual ou os botões da rota, aumente `VERSAO_PAGINAS` em
`publicar_pedidos.py`, para o robô refazer as páginas já publicadas.

O visual (cores, letra, listas, menu) fica em arquivos comuns, que todos os dias
e as três revendas leem na hora, sem refazer página: `docs/visual.css` (tudo),
`docs/app.css` e `docs/app.js` (rota do motorista) e `docs/painel.js` (resumo do
dia, uma linha por rota e as gavetas dos painéis). Eles reorganizam na tela o que
a página já traz; por isso, ao trocar `id` ou classe em `site_generator.py`,
confira esses arquivos. Mudança só neles não pede `VERSAO_PAGINAS` novo. A letra
é a Inter (`docs/assets/inter.woff2`, licença ao lado).

Cada parada leva `notas` (pedido -> notas fiscais, coluna NF dos Pedidos; lista
vazia = sem nota) na página da rota e em `ROTAS`, dos painéis. O texto "Pedido 8,
NF 123" sai de `Acesso.pedidosENotas`. Vale para os dias montados pelos Pedidos.

Quem entra com o próprio código de motorista (não pela placa) vê na lista os
números do mês: clientes entregues, para voltar e rotas feitas (marcações no
Firestore) e dois índices de devolução, tirados dos Pedidos: no faturamento (Vlr
Retorno / Vlr Total) e nos pedidos (com algum retorno / total). Só contam linhas
com código de motorista. `indice_devolucao.py` calcula e guarda na função
`indices` do Supabase (`supabase/indices/`), sem valores em reais; cada motorista
lê apenas os dele. Troca de motorista no painel entra nas três revendas.
A tela traz o anel da rota do dia, as entregas por dia e os medidores de devolução;
a meta (2%, amarelo até 3%) são `META` e `ATENCAO` em `docs/acesso.js`.

Na lista do motorista (`docs/acesso.js`), **Última rota** leva ao último dia em que
ele teve rota e **Mês** mostra os dias dele. O aviso **Falta finalizar** traz as
rotas dele de dias anteriores sem finalização, com o dia e a placa: vale a partir
de 01/01/2027 (`COBRA_DESDE`) e por 15 dias, porque depois disso o banco não aceita
mais. Cliente sem localização no mapa só é avisado em "Todas as rotas", da gestão.

## Volumes da ficha de comodato

`volumes_comodato.py` soma, por cliente e produto da ficha, o que foi comprado no
mês anterior e no corrente (venda com nota, sem cancelada e sem o que voltou) e
grava `VOLUMES COMODATO.json` na biblioteca de confirmações: em `GERAL` e na pasta
de cada vendedor, só com a carteira dele. O sistema de pedidos preenche a ficha
com isso. Mês sem arquivo de Pedidos fica fora do arquivo, em vez de virar zero.

## Botões "Avisar o vendedor" e "Avisar o supervisor" (envio pelo motorista)

Depois de marcar Entregue ou Devolução, o motorista vê dois
botões, um para o vendedor do pedido e outro para o supervisor (`supervisor`
em `revendas.py`). Cada um abre o
WhatsApp dele com a mensagem pronta; ele só toca em enviar. Não tem custo.

Os números vêm da lista "Contatos WhatsApp" do SharePoint, pelo código no nome
do contato ("Vendedor 101", "Supervisor 400"). O robô confere a lista a cada
execução; para incluir ou trocar um número, basta mudar lá, com a revenda na coluna
Revenda (Araguaína, Guaraí ou Araguatins). Só vendedores e o supervisor dos avisos
(400, 200 e 300) vão na página da rota, que só abre depois do login. Os números
não ficam no repositório: o `.pedidos_state.json` guarda só uma marca deles.
Código sem número na lista: o botão mostra "(escolher contato)".

## Posição do motorista ao vivo na rota

O mapa da rota mostra o motorista andando, pelo GPS do próprio celular
(`mostrarPosicao`, em `docs/app.js`), a próxima parada e o botão "Seguir minha
posição". Essa posição fica **só na tela do aparelho**: nunca grave no
Firestore nem no site, que são abertos. O registro único feito ao abrir a rota
(`registrarLocalizacao`, em `docs/app.js`) vai para a tabela
`acesso.localizacao`, no Supabase, que só a gestão lê.

## Troca de motorista e placa no painel do controlador

O botão "Trocar motorista ou placa" de cada rota grava só esses dois campos no
Firestore (`ajustes_rotas`). A lista e a rota do motorista mudam na hora. Na
execução seguinte, o robô (`trocas_de_rota.py`) leva a troca para as colunas
Motorista e Placa dos arquivos ENTREGAS e POSICOES no SharePoint. O arquivo de
Pedidos não muda, porque vem do ERP. A regra das placas (`EmRota`) continua
valendo pela placa original.

## Situação da rota (aba Caminhões do SharePoint)

`enviar_confirmacoes.py` grava em cada pedido do ENTREGAS a coluna
`SituacaoRota`, que é da rota inteira: Programada, Em andamento, Finalizada
(pelo motorista), Concluída (todo pedido com Entregue, Devolução ou acerto do
financeiro) ou Sem conclusão (passou de `DIAS_ROTA_ABERTA` dias). As rotas "Em
andamento" de dias anteriores continuam ligadas ao caminhão no arquivo POSICOES
e na aba Caminhões, porque há rota que leva 2 a 3 dias.

As colunas `Latitude` e `Longitude` são as do cadastro do cliente (vazias quando
ele não tem) e servem para a aba Caminhões mostrar as paradas da rota no mapa.

## Cores e nomes no mapa

No mapa da rota e no dos painéis, o pino fica verde em Entregue, vermelho em
Devolução e âmbar em Voltar depois / Fechado, na hora em que o motorista marca.
Nos painéis, a parada pendente tem a cor do motorista, e a marcada guarda essa cor
na borda; por isso `PALETA_CORES` não pode ter verde, vermelho nem amarelo. O
nome do cliente fica ao lado do pino (`docs/nomes-no-mapa.js`): onde não cabem
todos, aparecem os que cabem, e os outros surgem ao aproximar.

## Caminhão ao vivo para a gestão

O painel do controlador e a rota aberta mostram o caminhão pelo rastreador, a
cada 20 segundos, e dizem se ele está no cliente (até 150 m da coordenada do
cadastro) e há quanto tempo está parado (`docs/caminhoes.js`). O painel do
controlador mostra também os veículos fora das rotas dele, em uma lista à parte.
O botão **Caminhões**, no painel do controlador e no Painel ADM
Geral, mostra a frota toda no mapa, com ou sem rota; no ADM Geral nada aparece
antes do toque, e em dia antigo ele leva para a tela de hoje. Só funciona no
aparelho **liberado**: a chave vem do botão "Ver com a rota dos pedidos", na aba
Caminhões do SharePoint, que vendedor e supervisor de vendas não abrem (o painel
do supervisor também não mostra), e fica só naquele aparelho. A
senha do painel não protege isso. A chave e as posições nunca podem ir para este
repositório nem para o Firestore. Quem consulta a Infleet é a função `posicoes`
do Supabase.

## Painéis da gestão dentro do SharePoint

A aba **Rotas** do sistema de pedidos (pacote `pedidos-og`, desde a 1.51) abre os
mesmos painéis do site sem sair do SharePoint. A tela do motorista continua só no site.

- **Dados:** `enviar_paineis.py` grava, a cada execução do robô, as rotas de cada dia em
  `ConfirmacoesEntrega/<revenda>/GERAL/ROTAS/` (um arquivo por dia e o `DIAS.json`).
  Só sobe o dia que mudou. As marcações e os ajustes seguem no Firestore, na hora.
- **Telas:** `sharepoint/montar_paineis.py` monta um arquivo só, a partir de
  `site_generator.py` e de `docs/*.js`. Nada é copiado à mão: **mudou o painel do site,
  é preciso montar e publicar outro pacote** para mudar também no SharePoint. Se um
  trecho esperado mudou, a montagem para com erro.
  `cd sharepoint && npm ci && python montar_paineis.py <pasta de saída>`
- **Quem vê:** a permissão da pasta `ROTAS`. A conta "Supervisor NNN" cai direto no
  painel de vendas da própria revenda, sem código e sem nada de caminhão. Os painéis
  que alteram rota (Controlador, Analista, ADM Geral) pedem o mesmo código e senha do site.
- **Caminhões:** a chave vem de `LOCALIZACAO/ao-vivo.json`, com a permissão de quem abriu.
  O supervisor de vendas não lê essa pasta, e o painel dele não traz esse código.

## Telefone do cliente na rota

Ao lado do nome de cada cliente há um botão para ligar, com os números das
colunas `Fone(1)` (CB) e `Fone(2)` (CC) da base de clientes. Número incompleto
ou sem DDD não aparece.

Os telefones vão na página da rota, que só abre depois do login.

Número de celular ganha também o botão **Cliente** na linha do WhatsApp, ao lado
do vendedor e do supervisor (`whatsDoCliente`, em
`docs/app.js`): abre a conversa com uma
mensagem só, para quando o motorista está no local e encontra fechado ou sem
ninguém para receber: dia em que o pedido foi feito e nota fiscal, sem o número
do pedido. Quem está com a rota toca em enviar. Telefone fixo fica só com o botão de ligar.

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
