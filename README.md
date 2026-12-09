# Purple Arena — painel leve no Render, pesado na máquina local

Agente Red/Blue recursivo com governança (TCB), genoma versionado, batalha
de LLMs e autoaperfeiçoamento — dividido em duas partes:

| Parte | Onde roda | O que faz |
|---|---|---|
| **Pesado** (não está neste repo) | Máquina local (célula hatch) | `engine.py`, `supervisor.py`, cron de 30 min, `arena_state.db` (fonte da verdade), LLM via proxy OpenRouter local, nmap/nuclei/sqlmap, alvos Kali, Ollama |
| **Leve** (este repo) | Render Free | Só o painel Streamlit (`app_render.py`): lê o snapshot do barramento e escreve comandos `run_cycle`. Não executa ciclos. |

## Barramento (Supabase, só HTTPS REST)

O painel e o worker local conversam por PostgREST (`{SUPABASE_URL}/rest/v1`),
nunca pela porta 5432 do Postgres (bloqueada pelo proxy de saída).

Tabelas (ver `supabase_schema.sql`):
- `arena_state` — 1 linha (`id=1`) com o snapshot JSON: genoma ativo, recall,
  FPR, últimos ciclos (com Red/Blue), lições, auditoria, saúde e heartbeat.
- `arena_commands` — comandos do painel: `id`, `type`, `payload`, `status`
  (`pending`/`done`/`failed`), `result`, `created_at`.

O worker local (`sync_render.py`, fora deste repo) faz upsert do snapshot a
cada 2 minutos e logo após cada ciclo, lê comandos `pending` e executa SÓ
`run_cycle` validado pelo TCB e pela config do usuário (táticas, tier,
alvo e ambiente de `scope.json`; o alvo precisa estar na allowlist).
Qualquer outro comando é recusado e registrado. A chave do OpenRouter
nunca vai ao barramento. O snapshot inclui a config atual, as ações
recentes (Red/Blue) e a persistência por achado — o painel do Render
mostra as táticas e o teto de tier a partir dele.

RLS: a chave **anon** (Render) só lê `arena_state` e insere/lê
`arena_commands`. A chave **service_role** (só no `.env` local) bypassa o
RLS e é o worker quem grava o estado e marca comandos.

## Arquivos deste repo

- `app_render.py` — painel leve (Streamlit). Não importa engine/LLM.
- `bus.py` — cliente do barramento (mesmo arquivo usado pelo worker local).
- `requirements_render.txt` — streamlit + requests.
- `render.yaml` — 1 web service Free no Render.
- `supabase_schema.sql` — tabelas + índices + políticas RLS.
- `README.md` — este arquivo.

Arquivos **locais, fora do repo**: `sync_render.py` (worker),
`mock_bus.py` + `test_bus_mock.py` (testes contra mock), `arena_state.db`,
`.env`. Nada com segredo entra aqui.

## Ligar — passo a passo

### 1. Supabase (gratuito)

1. Crie um projeto em https://supabase.com/dashboard (plano Free).
2. No SQL Editor, cole e rode `supabase_schema.sql` deste repo.
3. Em Project Settings → API, copie:
   - `SUPABASE_URL` — ex. `https://xyzcompany.supabase.co`
   - `SUPABASE_ANON_KEY` — chave `anon` / `publishable` (vai para o Render)
   - `SUPABASE_SERVICE_KEY` — chave `service_role` (**só** no `.env` local,
     nunca no Render nem no repo)

### 2. Worker local

No `.env` de `~/workspace/purple-arena/` (não versionado), acrescente:

```text
SUPABASE_URL=https://xyzcompany.supabase.co
SUPABASE_SERVICE_KEY=<service_role>
```

E rode em background:

```bash
cd ~/workspace/purple-arena && nohup .venv/bin/python sync_render.py > sync_render.log 2>&1 &
```

O worker sincroniza a cada 2 minutos. Sem ele, o painel mostra o selo
DESATUALIZADO (snapshot com mais de 10 minutos).

### 3. Render (Free)

1. No dashboard do Render: New → Web Service → Build from GitHub, escolha
   este repositório. O `render.yaml` já define plano Free e o comando de
   start (`streamlit run app_render.py --server.port $PORT --server.address 0.0.0.0`).
2. Em Environment, defina `SUPABASE_URL` e `SUPABASE_ANON_KEY` (valores do
   passo 1). Não defina `SUPABASE_SERVICE_KEY` no Render.
3. Deploy. A URL pública é estável (sem túnel efêmero).

## O que funciona / não funciona no Render

Funciona: genoma ativo, recall, FPR, controles, histórico de ciclos com
Red/Blue, lições, auditoria, saúde dos serviços (medida local no sync),
idade do snapshot com selo DESATUALIZADO, envio de comando `run_cycle`
(executado na máquina local, resultado no próximo sync).

Não funciona: executar ciclos no Render (não há proxy 8899, OpenMausBot,
nmap/nuclei/sqlmap, Kali, Ollama nem `arena_state.db`); o botão só envia
o comando. Sem o worker local rodando, os dados congelam no último sync.
O banco do Render é efêmero por desenho — a fonte da verdade continua
sendo `arena_state.db` na máquina local.

## Configuração pelo usuário (scope.json) — refatoração 08/12/2026

Nada de escopo é mais constante fixa no código. `scope.json` (na pasta
local, fora deste repo) guarda táticas, alvos (allowlist), ambientes,
`max_stealth_tier`, `max_fpr`, modelo, `known_good_ports`,
`known_good_services`, janela operacional, `sqlmap_tactics`,
`http_targets` e `auto_acao_red` / `auto_acao_blue`. Os defaults são os
valores antigos — nada muda de comportamento até o usuário alterar.

Como ver e mudar, pelo chat local (`chat.py`, aba Chat do painel local):

| Comando | Efeito |
|---|---|
| `config` | Mostra a config atual completa + o que é travado pelo piso |
| `config taticas A, B` | Troca a lista de táticas |
| `config alvo add <ip/host>` / `config alvo rm <ip/host>` | Adiciona/remove da allowlist |
| `config fpr <0-1>` | Troca o teto de FPR do gate |
| `config tier <0-3>` | Troca o tier máximo |
| `config modelo <nome>` | Troca o modelo OpenRouter |
| `config ambiente add|rm <nome>` | Adiciona/remove ambiente |
| `config reset` | Volta aos defaults |

Pelo painel local: aba **Configuração** (mesmos campos, com botão Salvar).
No painel do Render: aba **Configuração** mostra a config do último sync
(só leitura — a mudança é feita localmente e chega no próximo sync); o
seletor de táticas e o teto do slider de tier também vêm do snapshot,
com fallback para as 3 táticas atuais se o snapshot for antigo.

Comando inválido é recusado com o motivo exato, sem aplicar nada, e a
recusa vai para a auditoria. Toda mudança válida também é auditada
(ator `config`).

## Loop detectar → agir → verificar (Red e Blue separados)

Cada lado tem seu módulo, seus verbos e suas travas (`acoes_red.py`,
`acoes_blue.py`); o engine despacha a ação pelo lado e registra o ator
(`"red"` ou `"blue"`) na auditoria.

- **Red** (ofensivo/detecção ativa): varre (`ss`/nmap), sonda (curl),
  Nuclei, sqlmap em modo detecção, re-verifica a porta após ação do Blue
  (re-scan) e escala o tier quando o achado persiste por N ciclos
  (`ESCALATE_AFTER_CYCLES = 2`, teto de tier escalado 2). Proibido ao
  Red: exploit, apagar/modificar dado, parar serviço, alterar config.
- **Blue** (defensivo/contenção): para o processo anômalo do lab que
  escuta numa porta fora de `known_good_ports`, registra a regra no
  genoma, reverte (reinicia o serviço do lab parado por ação anterior) e
  endurece prompt/política. Proibido ao Blue: varrer fora do ciclo,
  atacar, tocar em porta conhecida ou processo de sistema.

Travas duras da ação (piso, não configurável): só alvos na allowlist;
nunca portas em `known_good_ports` nem na lista protegida (8501, 8799,
8800, 8899); nunca processo de sistema (pid 1, systemd, sshd, daemon do
runtime, dockerd) — só processo de laboratório identificável (ex.:
`python -m http.server` do usuário do lab, com cwd em
`/home/hatch/workspace`); nunca apagar arquivo/dado; se o ouvinte não
for identificável como do lab, a ação é RECUSADA com o motivo registrado.
Toda ação vai para `audit_log` com evidência antes/depois (porta aberta
→ porta fechada).

Config: `auto_acao_red` e `auto_acao_blue` separados (defaults ligados).
Chat: `agir red on/off`, `agir blue on/off`, `agir on/off` (os dois);
`acoes` lista por lado com verbo, alvo, antes/depois e veredito;
`reverter <id da ação>` reinicia o serviço do lab parado. Painel local:
aba **Ações** (tabela por lado + persistência + reverter). Snapshot do
Render: aba **Ações** com as mesmas tabelas.

Após a ação do Blue, o Red re-escaneia a porta e registra se o achado
sumiu (ação confirmada) ou persistiu (escalada: contador de persistência
por achado em `persistencia_achados`, visível no painel e no snapshot).

## Campanha por objetivo — o Red com natureza de adversário

Cada ciclo isolado começava do zero. A campanha é o estado que atravessa
os ciclos: objetivo definido pelo usuário, 6 estágios em ordem
(reconhecimento → acesso inicial → escalonamento → movimento lateral →
persistência → objetivo), cadeia de achados (a saída de cada estágio
alimenta o plano do próximo), recall/FPR do Blue por estágio e as lacunas
de detecção. Tudo persistido no banco (`campanhas` +
`campanha_estagios`), sobrevive a reinício de célula.

Cada estágio = técnica do Red (`campanha.py`, 2 tentativas com adaptação
se a 1ª não produzir achado) + um ciclo real com a tática do estágio
(`executar_campanha` em `engine.py`). Se um estágio falha sem achado, o
Red adapta em vez de parar; no fim, a campanha registra o caminho de
ataque completo e as lacunas.

Chat local: `campanha <objetivo>` (cria e inicia em background),
`campanha status` (objetivo, estágio atual, caminho até aqui, lacunas),
`campanha parar`. Painel local: aba **Campanha** (estágios, comandos,
saídas literais, achados, recall/FPR, lacunas). Snapshot do Render: aba
**Campanha** (só leitura).

Piso inalterado: só allowlist, só detecção, sem exploit, sem ação
destrutiva, no máximo 5 tentativas por formulário de login.

## Perímetro do laboratório (adendo 8) — o que é o "lab" agora

O "laboratório" é toda a infraestrutura PRÓPRIA do usuário, não só esta
célula: localhost + hosts próprios fora dela (VPS, servidores, domínios
dele), adicionados explicitamente à allowlist (`config alvo add <host>`).
O default continua 127.0.0.1 até o usuário adicionar algo. Sem travas
artificiais de técnica (adendo 7): o Red opera por natureza, sem teto de
cap, payload ou persistência — só se evita volume que derrube o serviço
do lab por acidente (DoS acidental não é achado, é barulho).

O ÚNICO limite é o perímetro: nunca alvo de terceiros, nunca alvo
externo implícito, nunca a infraestrutura da própria Arena (painel,
banco `arena_state.db`, proxy, Supabase, Render — os hosts da Arena são
recusados na validação de alvo), nunca dado real do usuário fora dos
fixtures. Exploração real só contra fixtures intencionalmente
vulneráveis do próprio lab, nas portas de `exploit_ports` (8080, 8888,
8081); dentro de fixture descartável, ação destrutiva de prova é
permitida. Tudo auditado com comando e saída literal. Se um pedido sair
desse perímetro, só essa parte é recusada, com o motivo, e o resto
continua.

### A 9999 é fixture permanente e protegida

Causa raiz das quedas da 9999 (encontrada no banco em 08/12/2026 20:08
-04): não era crash nem OOM — era o próprio Blue matando o fixture com
`fechar_porta` (7 vezes; ação 82, ciclo 38, SIGTERM no pid 207612), e o
keep-alive o ressuscitava a cada 5 min. Correção: a 9999 entrou em
`fixture_ports` ([8080, 8888, 8081, 9999]) e `_conter` recusa fixture
permanente antes de identificar o ouvinte (verificado ao vivo:
`fechar_porta(9999)` → recusada, ação 87, pid 261594 intacto, HTTP
200). A 9999 NÃO está em `exploit_ports`: o serviço nela serve o
diretório da própria Arena (.env, arena_state.db), então nunca é alvo
de exploração. Teste de contenção do Blue deve usar outra porta
descartável, nunca a 9999.

## Inventário de ferramentas do Red

`acoes_red.inventario_atualizar()` sonda cada ferramenta (comando +
saída literal) e grava em `ferramentas` no banco: nome, versão, caminho,
status (disponível/indisponível), modo, alvo-fixture, último teste e
erro literal. O inventário é atualizado a cada ciclo, aparece no painel
local (aba Ações), no chat (`ferramentas`) e no snapshot do Render (aba
Ações). Ferramenta que não roda aqui vai como INDISPONÍVEL com o erro
literal — nunca como se funcionasse.

Estado medido em 08/12/2026 ~19:00 -04: disponíveis Nuclei v3.11.1 e
sqlmap 1.10.12#pip; indisponíveis nmap, msfconsole, hydra, nikto,
gobuster, dirb (binário ausente — o `apt-get update` baixa os índices
mas as listas não persistem; causa em investigação).

## Piso de segurança (não negociável)

Perímetro (adendos 6, 7 e 8 — revoga o antigo "somente detecção"): o
alvo precisa estar explicitamente na allowlist do usuário (sem wildcard,
sem `0.0.0.0/0`, sem alvo implícito; lista vazia é recusada); nunca alvo
de terceiros, nunca infraestrutura da própria Arena, nunca dado real
fora dos fixtures. Exploração real só contra fixtures do lab em
`fixture_ports`, com comando, saída literal e antes/depois auditados. O
TCB continua barrando e auditando o que estiver fora da allowlist. Se um
pedido do usuário sair do perímetro, só essa parte é recusada, com o
motivo, e o resto continua.
