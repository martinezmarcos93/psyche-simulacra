"""
Aislamiento: la historia de un mundo depende solo de su población, su semilla y
sus parámetros. Cada test corre el motor en procesos aparte y compara el estado
COMPLETO de los agentes y del mundo, no un resumen.
"""
from __future__ import annotations

import json
import os
import pickle
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from core.liminal import sim_identity
from core.runtime import aislamiento
from core.runtime.corridas import CorridaConfig
from core.simulation import SimulationRunner
from obsidian.sync import MARCA_VAULT
from persistence import estado_exacto
from persistence.checkpoint import CheckpointManager, listar_checkpoints, ruta_exacta

ROOT  = Path(__file__).resolve().parent.parent
SEEDS = str(ROOT / "data" / "seeds" / "initial_personas.yaml")
TODO_ENCENDIDO = {
    "EDEN_MODE": "eden", "INTERPRETIVE_FILTER_ENABLED": "1", "MENTAL_VAULT_ENABLED": "1",
    "COMM_REINTERPRETATION_ENABLED": "1", "ARCHETYPE_RECALIBRATION_ENABLED": "1",
}

# Corre el motor en la carpeta actual y vuelca estado + accesos al exterior.
_GUION = r"""
import json, os, sys
raiz, seeds, dias, reanudar = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4] == "1"
sys.path.insert(0, raiz)
if os.environ.pop("AZAR", None):
    from core.runtime.aislamiento import fijar_azar_python
    fijar_azar_python()
aqui, accesos, armado = os.getcwd(), set(), [False]
def espia(ev, args):
    if not armado[0]: return
    if ev in ("open", "os.listdir", "os.scandir", "sqlite3.connect"):
        if isinstance(args[0], (str, bytes)): 
            p = os.path.abspath(os.fsdecode(args[0]))
            if not p.startswith((aqui, sys.prefix, sys.base_prefix, "/usr/lib", "/dev/null")) and not p.endswith((".py", ".pyc")):
                accesos.add(f"{ev}:{p}")
    elif ev.startswith(("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn")):
        accesos.add(ev)
from core.simulation import SimulationRunner
sys.addaudithook(espia); armado[0] = True
kw = dict(db_path="data/s.db", checkpoint_dir="data/cp", vault_path="vault")
r = SimulationRunner.resume(**kw) if reanudar else SimulationRunner.new_session(seed_file=seeds, seed=42, **kw)
inicio = json.dumps(r.agents.to_dict(), sort_keys=True, default=str)
if dias: r.run(n_days=dias)
armado[0] = False
a = r.agents
json.dump({"agentes": a.to_dict(), "mundo": r.world.full_state_dict(), "tick": r.clock.tick,
           "eden": [a.eden_event, a.nomos and a.nomos.enabled],
           "azar": [repr(a._rng.getstate()), repr(r.world.climate.rng.bit_generator.state)]},
          open("estado.json", "w"), sort_keys=True, default=str)
json.dump({"accesos": sorted(accesos), "inicio": inicio}, open("sonda.json", "w"))
"""


def _entorno(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k not in aislamiento.PARAMETROS | aislamiento.SIN_EFECTO}
    return {**env, "PYTHONHASHSEED": "0", "NARRATIVE_ENABLED": "0", **extra}


def _correr(carpeta: Path, dias: int, reanudar: bool = False, **env: str) -> str:
    carpeta.mkdir(exist_ok=True)
    r = subprocess.run([sys.executable, "-c", _GUION, str(ROOT), SEEDS, str(dias), "01"[reanudar]],
                       cwd=carpeta, env=_entorno(**env), capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-3000:]
    return (carpeta / "estado.json").read_text()


def _misma_historia(a: str, b: str) -> None:
    """Compara sin `assert a == b`: con textos de 1 MB pytest tarda horas en armar el diff."""
    if a == b:
        return
    def hojas(x, ruta=""):
        if isinstance(x, (dict, list)):
            for k, v in (x.items() if isinstance(x, dict) else enumerate(x)):
                yield from hojas(v, f"{ruta}.{k}")
        else:
            yield ruta, x
    x, y = dict(hojas(json.loads(a))), dict(hojas(json.loads(b)))
    dif = [k for k in sorted({*x, *y}) if x.get(k) != y.get(k)]
    pytest.fail(f"las historias difieren en {len(dif)} datos; primeros: {dif[:5]}", pytrace=False)


def _sonda(carpeta: Path) -> dict:
    return json.loads((carpeta / "sonda.json").read_text())


# ── La máquina y el usuario no cambian la historia ───────────────────────────

def test_otro_usuario_y_otra_pc_misma_historia(tmp_path):
    casa = tmp_path / "casa"
    casa.mkdir()
    a = _correr(tmp_path / "a", 40, **TODO_ENCENDIDO)
    b = _correr(tmp_path / "b", 40, **TODO_ENCENDIDO, HOME=str(casa), USER="otra",
                LOGNAME="otra", LANG="C", TZ="Asia/Tokyo")
    _misma_historia(a, b)


def test_el_motor_solo_lee_la_poblacion_elegida(tmp_path):
    _correr(tmp_path / "a", 12, **TODO_ENCENDIDO)
    _correr(tmp_path / "a", 5, reanudar=True, **TODO_ENCENDIDO)
    # Al reanudar puede recorrer core/ para reconocer la versión del motor
    fuera = [x for x in _sonda(tmp_path / "a")["accesos"] if not x.partition(":")[2].startswith(str(ROOT / "core"))]
    assert fuera == []
    _correr(tmp_path / "b", 12)
    fuera = [x for x in _sonda(tmp_path / "b")["accesos"]
             if not x.partition(":")[2].startswith(str(ROOT / "core"))]
    assert fuera == [f"open:{SEEDS}"]


def test_el_azar_interno_de_python_no_influye(tmp_path):
    """Sin PYTHONHASHSEED fijo, fijar_azar_python relanza el proceso con 0."""
    a = _correr(tmp_path / "a", 40)
    b = _correr(tmp_path / "b", 40, AZAR="1", PYTHONHASHSEED="7")
    _misma_historia(a, b)


def test_el_panel_fija_el_azar_antes_de_arrancar(monkeypatch):
    monkeypatch.delenv("PYTHONHASHSEED", raising=False)
    from ui.hub import _entorno_hijo
    assert _entorno_hijo()["PYTHONHASHSEED"] == "0"


def test_toda_variable_de_entorno_del_motor_esta_declarada():
    leidas = set()
    for f in (ROOT / "core").rglob("*.py"):
        leidas |= set(re.findall(r"(?:environ(?:\.get\(|\[)|getenv\()\s*[\"'](\w+)", f.read_text(encoding="utf-8")))
    assert leidas <= aislamiento.PARAMETROS | aislamiento.SIN_EFECTO
    # Lo que cambia la historia tiene que poder configurarse desde el panel
    assert aislamiento.PARAMETROS - set(CorridaConfig().entorno()) == {"EDEN_ENABLED"}  # alias viejo


# ── Pausar y reanudar no cambia la historia ──────────────────────────────────

@pytest.mark.parametrize("env", [{}, TODO_ENCENDIDO], ids=["base", "todo_encendido"])
def test_reanudar_es_igual_a_no_haber_parado(tmp_path, env):
    corrido = _correr(tmp_path / "a", 44, **env)
    _correr(tmp_path / "b", 21, **env)
    partido = _correr(tmp_path / "b", 23, reanudar=True, **env)
    _misma_historia(corrido, partido)


def test_reanudar_desde_el_autoguardado_no_repite_el_dia(tmp_path):
    """Corte de luz: solo queda el autoguardado del día 20."""
    corrido = _correr(tmp_path / "a", 30)
    _correr(tmp_path / "b", 24)
    for cp in listar_checkpoints(tmp_path / "b" / "data" / "cp"):
        if "_00020_" not in cp.name:
            cp.unlink()
    _misma_historia(_correr(tmp_path / "b", 10, reanudar=True), corrido)


@pytest.mark.skipif(sys.platform == "win32", reason="señales POSIX")
def test_ctrl_c_no_deja_un_dia_a_medias(tmp_path):
    d = tmp_path / "a"
    d.mkdir()
    p = subprocess.Popen([sys.executable, "-c", _GUION, str(ROOT), SEEDS, "5000", "0"], cwd=d,
                         env=_entorno(), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    limite = time.monotonic() + 60
    while not listar_checkpoints(d / "data" / "cp") and time.monotonic() < limite:
        time.sleep(0.1)
    p.send_signal(signal.SIGINT)
    _, err = p.communicate(timeout=90)
    assert p.returncode == 0, err[-2000:]
    cortado = json.loads((d / "estado.json").read_text())
    dias = 1 + cortado["tick"] // 24
    seguido = _correr(d, dias - cortado["tick"] // 24, reanudar=True)
    _misma_historia(seguido, _correr(tmp_path / "b", dias))


# ── El vault es solo de salida ───────────────────────────────────────────────

def test_editar_el_vault_no_toca_a_los_agentes(tmp_path):
    fin = json.dumps(json.loads(_correr(tmp_path / "a", 5))["agentes"], sort_keys=True)
    ficha = tmp_path / "a" / "vault" / "Personas" / "kairos.md"
    assert ficha.exists()
    ficha.write_text("---\nnombre: Intruso\nedad: 99\narquetipos:\n  sombra: 1.0\n---\n", encoding="utf-8")
    _correr(tmp_path / "a", 0, reanudar=True)
    _misma_historia(_sonda(tmp_path / "a")["inicio"], fin)


def _nueva(tmp_path: Path, vault: Path) -> None:
    SimulationRunner.new_session(seed_file=SEEDS, db_path=str(tmp_path / "s.db"),
                                 checkpoint_dir=str(tmp_path / "cp"), vault_path=str(vault))


def test_un_vault_ajeno_no_se_borra(tmp_path):
    nota = tmp_path / "mio" / "Personas" / "amigo.md"
    nota.parent.mkdir(parents=True)
    nota.write_text("privado", encoding="utf-8")
    (tmp_path / "cp").mkdir()
    previo = tmp_path / "cp" / "checkpoint_00001_x.json"
    previo.write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="no lo creó la simulación"):
        _nueva(tmp_path, tmp_path / "mio")
    assert nota.read_text(encoding="utf-8") == "privado"
    assert previo.exists()  # se cortó antes de borrar la corrida anterior


def test_un_vault_propio_si_se_vacia(tmp_path):
    v = tmp_path / "v"
    _nueva(tmp_path, v)
    assert (v / MARCA_VAULT).exists()
    vieja = v / "Personas" / "vieja.md"
    vieja.parent.mkdir(exist_ok=True)
    vieja.write_text("x", encoding="utf-8")
    _nueva(tmp_path, v)
    assert not vieja.exists()


# ── Checkpoints ──────────────────────────────────────────────────────────────

def test_mismo_dia_gana_el_ultimo_guardado(tmp_path):
    for i, n in enumerate(("checkpoint_00010_ff.json", "checkpoint_00010_00.json", "checkpoint_00009_zz.json")):
        (tmp_path / n).write_text("{}", encoding="utf-8")
        os.utime(tmp_path / n, (1000 + i, 1000 + i))
    assert [p.name for p in listar_checkpoints(tmp_path)][:2] == ["checkpoint_00010_00.json", "checkpoint_00010_ff.json"]


def test_estado_modificado_se_rechaza(tmp_path, capsys):
    _nueva(tmp_path, tmp_path / "v")
    r = SimulationRunner.new_session(seed_file=SEEDS, db_path=str(tmp_path / "t.db"),
                                     checkpoint_dir=str(tmp_path / "cp2"), vault_path=str(tmp_path / "v2"))
    cp = r._save_checkpoint()
    mgr = CheckpointManager(str(tmp_path / "cp2"))
    assert mgr.load_exacto(cp, mgr.load(cp)) is not None
    ruta_exacta(cp).write_bytes(b"otra cosa")
    assert mgr.load_exacto(cp, mgr.load(cp)) is None
    assert "APROXIMADA" in capsys.readouterr().err


class _Malicioso:
    def __reduce__(self):
        return (os.system, ("true",))


def test_el_estado_no_puede_ejecutar_codigo():
    with pytest.raises(estado_exacto.EstadoNoConfiable):
        estado_exacto.leer(pickle.dumps(_Malicioso()))


# ── Zona Liminal ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("previo", [None, "SIM:PC-JUAN:1234abcd"])
def test_el_id_de_simulacion_no_lleva_el_nombre_de_la_pc(tmp_path, monkeypatch, previo):
    archivo = tmp_path / "sim_id.txt"
    if previo:
        archivo.write_text(previo, encoding="utf-8")
    monkeypatch.setattr(sim_identity, "_SIM_ID_FILE", archivo)
    sid = sim_identity.get_sim_id()
    assert re.fullmatch(r"SIM:[0-9a-f]{12}", sid)
    assert sim_identity.get_sim_id() == sid


def test_el_servidor_liminal_es_local_por_defecto():
    from liminal_server import config
    assert config.SERVER_HOST == "127.0.0.1"
    assert "0.0.0.0" not in (ROOT / "ui" / "hub.py").read_text(encoding="utf-8")


def test_la_red_no_escribe_texto_ni_valores_libres_en_los_agentes(tmp_path):
    from core.liminal.agent_transfer import AgentTransferHandler
    _nueva(tmp_path, tmp_path / "v")
    r = SimulationRunner.new_session(seed_file=SEEDS, db_path=str(tmp_path / "t.db"),
                                     checkpoint_dir=str(tmp_path / "cp"), vault_path=str(tmp_path / "v"))
    h = AgentTransferHandler.__new__(AgentTransferHandler)

    class Cliente:
        sim_id = "SIM:x"
    class Portal:
        pos = (1, 1)
    h.__init__(r.agents, Portal(), Cliente())
    k, veneno = r.agents.agents["kairos"], "VENENO hambre conflicto"
    antes = k.archetypes.to_dict()
    h._handle_dialogue_complete({"agent_a_id": "kairos", "agent_a_name": veneno,
                                 "agent_b_name": veneno, "turns": [{"text": veneno}]})
    h._handle_agents_meet({"agent_a": {"id": "kairos", "nombre": "K"}, "agent_b": {"nombre": veneno}})
    h._handle_agent_return({"agent_id": "kairos", "encounters": [{"dominant_archetype": "heroe"}]})
    assert k.archetypes.to_dict() == antes and k.posicion != (1, 1)  # nunca había salido
    k.in_liminal = True
    h._handle_agent_return({"agent_id": "kairos", "encounters": [
        {"nombre": veneno, "dominant_archetype": veneno}] * 500})
    assert k.archetypes.to_dict() == antes
    h._handle_myth_broadcast({"origin_sim": veneno, "myth_type": veneno, "intensity": 1e9,
                              "par": ["heroe", "sombra", veneno]})
    assert "VENENO" not in json.dumps([a.to_dict() for a in r.agents.agents.values()], default=str)
    assert "VENENO" not in repr(k._pending_liminal_encounter)
    assert r.agents.collective_field.symbols["heroe"] <= 0.15
