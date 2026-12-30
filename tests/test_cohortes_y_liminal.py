"""Personas en hexágonos liminales (no quedan congeladas) y registro de nacidos."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import core.agents.agent_core as ac
from core.metrics.cohortes import RegistroCohortes, cerca
from core.simulation import SimulationRunner

SEEDS = "data/seeds/initial_personas.yaml"


@pytest.fixture
def nueva(tmp_path, monkeypatch):
    seeds = str(Path(SEEDS).resolve())
    kw = dict(db_path="data/s.db", checkpoint_dir="data/cp", vault_path="vault")

    def crear(nombre: str = "a", reanudar: bool = False) -> SimulationRunner:
        (tmp_path / nombre).mkdir(exist_ok=True)
        monkeypatch.chdir(tmp_path / nombre)
        r = SimulationRunner.resume(**kw) if reanudar else SimulationRunner.new_session(seed_file=seeds, seed=42, **kw)
        r.narrator.enabled = False  # la variable de entorno se lee al importar: acá llegaría tarde
        return r
    return crear


@pytest.fixture
def muchos_nacimientos(monkeypatch):
    monkeypatch.setattr(ac, "_PROB_REPRO_DIARIA", 0.5)
    monkeypatch.setattr(ac, "_BOND_REPRODUCCION", -1.0)
    monkeypatch.setattr(ac, "_REPRO_FATIGA_MAX", 1.1)
    monkeypatch.setattr(ac, "_REPRO_NEEDS_MAX", 1.1)


# ── Hexágonos liminales ───────────────────────────────────────────────────────

def _parar_en_hex_liminal(r: SimulationRunner):
    """Pone a alguien en un hexágono liminal y le aplica los efectos de medianoche."""
    lhex = r.world.liminal_system.hexes[0]
    r.world.terrain.get(*lhex.coord).explored = True
    lhex.misterio = 0.0  # sin muerte inexplicable: se mide solo si sigue viviendo
    ag = next(a for a in r.agents.agents.values() if a.edad >= 16)
    ag.posicion = lhex.coord
    r.agents._process_liminal_hex_effects(r.clock.now, r.world.liminal_system)
    return ag, lhex


def test_quien_pisa_un_hex_liminal_sigue_viviendo_y_puede_salir(nueva):
    r = nueva()
    ag, lhex = _parar_en_hex_liminal(r)
    assert ag.en_hex_liminal and not ag.in_liminal
    antes, lugares = ag.needs.to_dict(), set()
    r.clock.on_tick(lambda tp: lugares.add(ag.posicion), priority=60)
    r.run(n_days=3)
    assert ag.needs.to_dict() != antes
    assert len(lugares) > 1, "no se movió en tres días"


def test_la_amplificacion_liminal_termina_al_salir(nueva):
    r = nueva()
    ag, lhex = _parar_en_hex_liminal(r)
    q, s = lhex.coord
    ag.posicion = (q + 1, s) if q < 79 else (q - 1, s)
    assert not ag.en_hex_liminal


def test_quien_viaja_a_otra_simulacion_sigue_suspendido(nueva):
    r = nueva()
    ag = next(iter(r.agents.agents.values()))
    ag.in_liminal = True
    antes, vividos = ag.posicion, []
    ag.update_biological = lambda *a: vividos.append(1)
    r.run(n_days=1)
    assert ag.posicion == antes and not vividos


def test_al_reanudar_los_viajeros_vuelven(nueva):
    r = nueva()
    next(iter(r.agents.agents.values())).in_liminal = True
    r.run(n_days=1)
    r = nueva(reanudar=True)
    assert not any(a.in_liminal for a in r.agents.agents.values())


# ── Registro de nacidos ───────────────────────────────────────────────────────

def _ag(aid, pos, edad=30, vivo=True):
    return NS(id=aid, posicion=pos, edad=edad, is_alive=vivo, in_liminal=False)


def _red(**vinculos):
    return NS(get_bond=lambda u, v: vinculos.get(f"{u}_{v}", 0.0))


NACE = [{"dia": 10, "id": "h", "nombre": "H", "padre_a": "a", "padre_b": "b"}]


def test_cerca_usa_distancia_hexagonal():
    assert cerca((5, 5), (5, 5)) and cerca((5, 5), (6, 4)) and cerca((5, 5), (4, 6))
    assert not cerca((5, 5), (6, 6)) and not cerca((5, 5), (7, 5))


def test_cuenta_la_compania_de_cada_dia():
    reg, red = RegistroCohortes(), _red(h_c=0.5)
    h = _ag("h", (5, 5), edad=0)
    dias = [
        [_ag("a", (5, 6)), _ag("b", (20, 20))],                # progenitor sin vínculo
        [_ag("a", (20, 20)), _ag("c", (5, 5))],                # adulto con vínculo
        [_ag("d", (4, 5))],                                    # adulto cualquiera
        [_ag("a", (5, 5), vivo=False), _ag("n", (5, 5), edad=8)],  # un muerto y un niño no acompañan
    ]
    for otros in dias:
        reg.registrar_dia({x.id: x for x in [h, *otros]}, red, NACE)
    f = reg.filas(14, NACE, [])[0]
    assert (f.dias_infancia_observados, f.dias_con_progenitor, f.dias_con_vinculo, f.dias_con_adulto) == (4, 1, 1, 3)
    assert (f.dia_muerte, f.causa, f.dias_vividos) == (None, "", 4)


def test_de_adulto_ya_no_suma_dias_y_la_muerte_queda_con_su_causa():
    reg = RegistroCohortes()
    reg.registrar_dia({"h": _ag("h", (5, 5), edad=15), "a": _ag("a", (5, 5))}, _red(), NACE)
    muertes = [{"agent_id": "h", "dia": 40, "causa": "plaga"}, {"agent_id": "b", "dia": 12, "causa": "vejez"}]
    f = reg.filas(99, NACE, muertes)[0]
    assert (f.dias_infancia_observados, f.dia_muerte, f.dias_vividos, f.causa) == (0, 40, 30, "plaga")
    assert (f.dia_muerte_progenitor_a, f.dia_muerte_progenitor_b) == (None, 12)


def test_los_nacidos_en_la_prehistoria_no_entran():
    reg = RegistroCohortes()
    reg.sincronizar(NACE)
    otro = {**NACE[0], "id": "h2"}
    assert [f.id for f in reg.filas(20, [*NACE, otro], [])] == ["h2"]


def _estado(r: SimulationRunner) -> str:
    return json.dumps([r.agents.to_dict(), r.world.full_state_dict(), repr(r.agents._rng.getstate())],
                      sort_keys=True, default=str)


def test_registrar_no_cambia_la_historia(nueva, muchos_nacimientos, monkeypatch):
    con = nueva("con"); con.run(n_days=12)
    monkeypatch.setattr(RegistroCohortes, "registrar_dia", lambda *a: None)
    sin = nueva("sin"); sin.run(n_days=12)
    assert con.agents.birth_log, "sin nacimientos el test no prueba nada"
    iguales = _estado(con) == _estado(sin)
    assert iguales


def test_reanudar_no_pierde_ni_repite_dias(nueva, muchos_nacimientos, tmp_path):
    nueva("seguido").run(n_days=14)
    nueva("partido").run(n_days=9)
    nueva("partido", reanudar=True).run(n_days=5)
    leer = lambda n: list(csv.DictReader(open(tmp_path / n / "data/metrics/cohortes.csv", encoding="utf-8")))
    filas = leer("seguido")
    assert filas and max(int(f["dias_infancia_observados"]) for f in filas) > 5
    assert filas == leer("partido")
