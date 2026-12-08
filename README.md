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
`run_cycle` validado pelo TCB (táticas Defense Evasion/Persistence/
Credential Access, tier 0–3, alvo só 127.0.0.1). Qualquer outro comando é
recusado e registrado. A chave do OpenRouter nunca vai ao barramento.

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
