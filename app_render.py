"""Painel LEVE da Purple Arena para o Render (Free).

Arquitetura dividida (ver README.md):
- PESADO fica na máquina local: engine, LLM, nmap/nuclei/sqlmap, Kali,
  Ollama, arena_state.db e o cron de 30 min. Nada disso existe aqui.
- ESTE painel só LÊ o snapshot do barramento (Supabase PostgREST via
  HTTPS) e ESCREVE comandos run_cycle nele. Não importa engine,
  llm_openrouter, resiliencia, stealth ou self_improve, e não executa
  nenhum ciclo localmente.

Os números mostrados são do ÚLTIMO SYNC do worker local, nunca ao vivo:
se o snapshot tiver mais de 10 minutos, o painel mostra o selo
DESATUALIZADO. O botão "Enviar comando" não executa nada — grava o
comando no barramento e a máquina local executa quando o worker lê.

Variáveis de ambiente (Render):
- SUPABASE_URL:      ex. https://xyzcompany.supabase.co
- SUPABASE_ANON_KEY: chave anon (RLS: só lê estado e insere comandos)
"""

import os
from datetime import datetime, timezone

import streamlit as st

from bus import Bus, BusError

STALE_SECONDS = 600  # 10 minutos


def _age_seconds(iso_text):
    if not iso_text:
        return None
    try:
        moment = datetime.fromisoformat(str(iso_text))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - moment).total_seconds()


st.set_page_config(page_title="Purple Arena — Painel (Render)", layout="wide")
st.title("Purple Arena: Agente Red/Blue Recursivo — Painel Remoto")
st.caption(
    "Pesado na máquina local, leve no Render. Os números abaixo são do "
    "último sync do worker local — nunca ao vivo."
)

try:
    bus = Bus()
except BusError as exc:
    st.error(f"Barramento não configurado: {exc}")
    st.stop()

try:
    row = bus.ler_estado()
except BusError as exc:
    st.error(f"Não consegui ler o estado do barramento: {exc}")
    st.stop()

if not row or not row.get("snapshot"):
    st.warning(
        "Sem snapshot ainda — o worker local ainda não sincronizou. "
        "Aguarde até 2 minutos e recarregue a página."
    )
    st.stop()

snap = row["snapshot"]
generated_at = snap.get("generated_at")
age = _age_seconds(generated_at)
if age is None:
    st.caption(f"Última sincronização: {generated_at}")
else:
    st.caption(f"Última sincronização: {generated_at} (há {int(age)}s)")
if age is not None and age > STALE_SECONDS:
    st.warning(
        f"DESATUALIZADO — snapshot com {int(age // 60)} min. O worker local "
        "pode estar parado; os números abaixo são do último sync, não ao vivo."
    )
else:
    st.success("Snapshot atualizado (menos de 10 min).")

# --- Comando remoto (não executa aqui) ---
snap_cfg = snap.get("config") or {}
tactics = snap_cfg.get("tactics") or ["Defense Evasion", "Persistence", "Credential Access"]
max_tier = int(snap_cfg.get("max_stealth_tier", 3))
with st.sidebar:
    st.header("Executar Ciclo (remoto)")
    st.caption(
        "O ciclo NÃO roda no Render: o comando vai para a máquina local, "
        "que executa e devolve o resultado no próximo sync (até ~2 min "
        "após o fim do ciclo)."
    )
    tactic = st.selectbox("Tática Alvo", tactics)
    tier = st.slider("Stealth Tier", min_value=0, max_value=max_tier, value=1)
    if st.button("Enviar comando run_cycle", type="primary", use_container_width=True):
        try:
            cmd = bus.escrever_comando(
                "run_cycle", {"tactic": tactic, "tier": tier}
            )
            st.success(
                f"Comando enviado (id {cmd['id']}), aguardando a máquina "
                "local. O resultado aparece no histórico após o próximo sync."
            )
        except BusError as exc:
            st.error(f"Falha ao enviar comando: {exc}")
    st.divider()
    st.header("Barramento")
    st.write(f"URL: {os.getenv('SUPABASE_URL', '')}")
    st.write("Chave: anon (só leitura de estado + envio de comandos)")

# --- Métricas do genoma ativo ---
genome = snap["genome"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Genoma Ativo", genome["version"])
c2.metric("Recall Medido", f"{genome['recall_score'] * 100:.1f}%")
c3.metric("FPR Medido", f"{genome['fpr_score'] * 100:.2f}%")
c4.metric("Controles Ativos", len(genome.get("controls") or []))
st.write(f"Ciclos totais (fonte local): {snap.get('cycles_total')}")
st.write("**Policy Prompt:**", genome.get("policy_prompt", ""))

tab_hist, tab_auto, tab_audit, tab_health, tab_cmd, tab_cfg, tab_acoes, tab_camp = st.tabs(
    ["Histórico da Arena", "Autoaperfeiçoamento", "Auditoria TCB", "Saúde", "Comandos",
     "Configuração", "Ações", "Campanha"]
)

with tab_hist:
    st.subheader("Histórico da Arena (últimos ciclos, do sync)")
    cycles = snap.get("cycles") or []
    if cycles:
        st.dataframe(cycles, use_container_width=True)
        detail = {c["id"]: c for c in snap.get("cycles_detail") or []}
        for row_cycle in cycles:
            cid = row_cycle["id"]
            det = detail.get(cid)
            if not det:
                continue
            with st.expander(
                f"Ciclo #{cid} — {row_cycle['genome_version']} "
                f"({row_cycle['tactic']}, Tier {row_cycle['stealth_tier']}) — "
                f"{row_cycle['verdict']}"
            ):
                st.subheader("Red (Achados Reais + OPSEC)")
                st.json(det.get("red"))
                st.subheader("Blue (Detecção & Mutação)")
                st.json(det.get("blue"))
    else:
        st.write("Nenhum ciclo no snapshot.")

with tab_auto:
    st.subheader("Autoaperfeiçoamento Recursivo Global")
    lessons = snap.get("lessons") or []
    st.write(f"Lições ativas: {len(lessons)}")
    if lessons:
        st.table(
            [
                {
                    "tipo": lesson["kind"],
                    "fato medido": lesson["pattern"],
                    "o que fazer": lesson["prescription"],
                    "vezes vista": lesson["times_seen"],
                    "vezes que ajudou": lesson["times_helped"],
                }
                for lesson in lessons
            ]
        )
    else:
        st.write("Nenhuma lição registrada no snapshot.")
    st.write("Tendência de recall por genoma:")
    st.table(snap.get("recall_trend") or [])
    if snap.get("tool_stats"):
        st.write("Rendimento por ferramenta/alvo:")
        st.table(snap["tool_stats"])
    st.write("Vereditos dos últimos 10 ciclos:")
    st.table(
        [{"veredito": k, "ciclos": v} for k, v in (snap.get("last_10_verdicts") or {}).items()]
    )

with tab_audit:
    st.subheader("Auditoria TCB (últimos registros, do sync)")
    audit = snap.get("audit") or []
    if audit:
        st.dataframe(audit, use_container_width=True)
    else:
        st.write("Sem registros de auditoria no snapshot.")

with tab_health:
    st.subheader("Saúde dos serviços (medida pelo worker local)")
    st.caption(
        "Medido na máquina local no momento do sync — não é uma "
        "verificação ao vivo a partir do Render."
    )
    health = snap.get("health") or {}
    if health:
        st.table(
            [
                {
                    "serviço": name,
                    "ok": "sim" if info.get("ok") else "não",
                    "http": info.get("http"),
                }
                for name, info in health.items()
            ]
        )
    else:
        st.write("Sem dados de saúde no snapshot.")

with tab_cmd:
    st.subheader("Comandos recentes")
    st.caption(
        "Comandos enviados por este painel e o status dado pelo worker local."
    )
    try:
        cmds = bus.ler_comandos_recentes(10)
    except BusError as exc:
        cmds = []
        st.warning(f"Não consegui listar comandos: {exc}")
    if cmds:
        st.table(
            [
                {
                    "id": c["id"][:8],
                    "tipo": c["type"],
                    "payload": str(c.get("payload")),
                    "status": c["status"],
                    "resultado": str(c.get("result") or "")[:200],
                    "criado": c.get("created_at"),
                }
                for c in cmds
            ]
        )
    else:
        st.write("Nenhum comando registrado.")

with tab_cfg:
    st.subheader("Configuração do usuário (scope.json, do sync)")
    st.caption(
        "Só leitura aqui: a config é alterada no chat/painel local "
        "(`config ...`) e chega ao Render no próximo sync. O perímetro "
        "(allowlist explícita, nunca infra da Arena, exploração real só em "
        "fixture_ports, Blue nunca toca porta conhecida nem processo de "
        "sistema) não muda por prompt."
    )
    if snap_cfg:
        st.table(
            [
                {"campo": k, "valor": str(v)}
                for k, v in snap_cfg.items()
            ]
        )
    else:
        st.write(
            "Snapshot antigo sem config — o worker local ainda não "
            "sincronizou após a refatoração."
        )

with tab_acoes:
    st.subheader("Ações Red / Blue — detectar → agir → verificar")
    st.caption(
        "Red observa e prova (escalada, re-verificação); Blue contém "
        "(fecha porta anômala do lab) e pode reverter. Separadas por lado."
    )
    acoes = snap.get("acoes") or []
    if acoes:
        for lado in ("red", "blue"):
            rows = [a for a in acoes if a.get("lado") == lado]
            if not rows:
                continue
            st.write(f"**{lado.upper()}**")
            st.table(
                [
                    {
                        "id": a["id"],
                        "verbo": a["verbo"],
                        "alvo": a["alvo"],
                        "status": a["status"],
                        "motivo": a["motivo"],
                        "verificado": "sim" if a.get("verificado") else "não",
                        "revertida": "sim" if a.get("revertida") else "não",
                        "ciclo": a.get("cycle_id"),
                        "criado": a.get("created_at"),
                    }
                    for a in rows
                ]
            )
    else:
        st.write("Nenhuma ação registrada no snapshot.")
    persist = snap.get("persistencia") or []
    if persist:
        st.write("Persistência (ciclos consecutivos com o achado aberto):")
        st.table(persist)
    st.divider()
    st.subheader("Inventário de ferramentas do Red (do sync)")
    ferr = snap.get("ferramentas") or []
    if ferr:
        st.table(
            [
                {
                    "ferramenta": f["nome"],
                    "status": f["status"],
                    "versão": f.get("versao") or "—",
                    "modo": f.get("modo"),
                    "último teste": f.get("ultimo_teste") or "—",
                    "erro": f.get("erro") or "",
                }
                for f in ferr
            ]
        )
    else:
        st.write("Snapshot antigo sem inventário — o worker ainda não sincronizou após a refatoração.")

with tab_camp:
    st.subheader("Campanha por objetivo (do sync)")
    st.caption(
        "Só leitura aqui: a campanha é criada no chat local "
        "(`campanha <objetivo>`) e chega ao Render no próximo sync."
    )
    camp = snap.get("campanha")
    if not camp:
        st.write("Nenhuma campanha registrada no último sync.")
    else:
        st.write(f"**Campanha #{camp['id']}** — {camp.get('objetivo')}")
        st.write(
            f"Status: {camp.get('status')} | estágio atual: "
            f"{camp.get('estagio_atual')}/6 | alvo: {camp.get('target')} | "
            f"ambiente: {camp.get('environment')}"
        )
        estagios = camp.get("estagios") or []
        if estagios:
            st.table(
                [
                    {
                        "ordem": e["ordem"] + 1,
                        "estágio": e["estagio"],
                        "tática": e["tactica"],
                        "status": e["status"],
                        "achados": len(e.get("achados") or []),
                        "recall Blue": f"{e['recall'] * 100:.0f}%" if e.get("recall") is not None else "—",
                        "FPR": e.get("fpr"),
                        "ciclo": e.get("cycle_id"),
                    }
                    for e in estagios
                ]
            )
        lacunas = camp.get("lacunas") or []
        if lacunas:
            st.write("**Lacunas de detecção:**")
            for lac in lacunas:
                st.write(f"- {lac}")
