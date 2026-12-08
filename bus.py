"""Cliente do barramento Purple Arena <-> Render.

O barramento é o Supabase (PostgREST via HTTPS). O acesso é SEMPRE por
HTTPS REST — nunca pelo protocolo wire do Postgres (porta 5432), que não
passa pelo proxy de saída desta máquina.

Tabelas (ver supabase_schema.sql):
- arena_state:    1 linha (id=1) com o snapshot JSON do estado local.
- arena_commands: comandos do painel (run_cycle), com status pending/done/failed.

Configuração por ambiente (nunca hardcode de chave):
- SUPABASE_URL (ou BUS_BASE_URL): ex. https://xyzcompany.supabase.co
- SUPABASE_SERVICE_KEY: só no worker local (.env) — bypassa RLS.
- SUPABASE_ANON_KEY: no Render — só lê o estado e insere comandos (RLS).
- BUS_API_KEY: alias genérico usado pelos testes contra o mock local.

Nenhuma credencial real trafega aqui além da chave do próprio barramento.
A chave do OpenRouter NUNCA passa por este módulo.
"""

import os

import requests


class BusError(Exception):
    """Erro do barramento com o texto literal da falha."""


def _config():
    base = os.environ.get("SUPABASE_URL") or os.environ.get("BUS_BASE_URL", "")
    key = (
        os.environ.get("SUPABASE_SERVICE_KEY")
        or os.environ.get("SUPABASE_ANON_KEY")
        or os.environ.get("BUS_API_KEY", "")
    )
    base = (base or "").rstrip("/")
    if base.endswith("/rest/v1"):
        rest = base
    elif base:
        rest = base + "/rest/v1"
    else:
        rest = ""
    return rest, key


class Bus:
    def __init__(self, base_url=None, api_key=None):
        rest, key = _config()
        self.rest = (base_url or rest or "").rstrip("/")
        if self.rest and not self.rest.endswith("/rest/v1"):
            self.rest += "/rest/v1"
        self.key = api_key or key
        if not self.rest or not self.key:
            raise BusError(
                "barramento não configurado: defina SUPABASE_URL e "
                "SUPABASE_ANON_KEY (Render) ou SUPABASE_SERVICE_KEY (worker local)"
            )

    def _headers(self, prefer=None):
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _req(self, method, path, timeout=15, prefer=None, **kwargs):
        try:
            resp = requests.request(
                method,
                self.rest + path,
                headers=self._headers(prefer),
                timeout=timeout,
                **kwargs,
            )
        except requests.RequestException as exc:
            raise BusError(f"barramento inacessível: {exc}")
        if resp.status_code >= 400:
            raise BusError(f"barramento HTTP {resp.status_code}: {resp.text[:300]}")
        return resp

    def ler_estado(self):
        """Retorna a linha do snapshot (dict) ou None se nunca sincronizado."""
        rows = self._req(
            "GET", "/arena_state?id=eq.1&select=id,snapshot,updated_at"
        ).json()
        return rows[0] if rows else None

    def escrever_estado(self, snapshot):
        """Upsert do snapshot (id=1). Retorna a linha gravada."""
        body = {
            "id": 1,
            "snapshot": snapshot,
            "updated_at": snapshot.get("generated_at"),
        }
        rows = self._req(
            "POST",
            "/arena_state?on_conflict=id",
            json=body,
            prefer="resolution=merge-duplicates,return=representation",
        ).json()
        return rows[0] if rows else None

    def ler_comandos_pendentes(self):
        """Comandos com status=pending, do mais antigo ao mais novo."""
        return self._req(
            "GET",
            "/arena_commands?status=eq.pending&order=created_at.asc&select=*",
        ).json()

    def ler_comandos_recentes(self, limit=10):
        """Últimos comandos (qualquer status), do mais novo ao mais antigo."""
        return self._req(
            "GET",
            f"/arena_commands?order=created_at.desc&limit={int(limit)}&select=*",
        ).json()

    def escrever_comando(self, tipo, payload):
        """Insere um comando pending. Retorna a linha criada (com id)."""
        rows = self._req(
            "POST",
            "/arena_commands",
            json={"type": tipo, "payload": payload, "status": "pending"},
            prefer="return=representation",
        ).json()
        return rows[0] if rows else None

    def marcar_comando(self, cmd_id, status, result=None):
        """Atualiza status (done/failed) e resultado de um comando."""
        body = {"status": status}
        if result is not None:
            body["result"] = result
        rows = self._req(
            "PATCH",
            f"/arena_commands?id=eq.{cmd_id}",
            json=body,
            prefer="return=representation",
        ).json()
        return rows[0] if rows else None


_default = None


def _bus():
    global _default
    if _default is None:
        _default = Bus()
    return _default


def ler_estado():
    return _bus().ler_estado()


def escrever_estado(snapshot):
    return _bus().escrever_estado(snapshot)


def ler_comandos_pendentes():
    return _bus().ler_comandos_pendentes()


def ler_comandos_recentes(limit=10):
    return _bus().ler_comandos_recentes(limit)


def escrever_comando(tipo, payload):
    return _bus().escrever_comando(tipo, payload)


def marcar_comando(cmd_id, status, result=None):
    return _bus().marcar_comando(cmd_id, status, result)
