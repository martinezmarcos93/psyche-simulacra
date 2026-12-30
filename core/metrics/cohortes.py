"""
Registro de la vida de cada persona nacida en el mundo (cohortes.csv, una fila por nacido).

Responde de qué mueren los nacidos, a qué edad y si alguien los acompañaba (ver
docs/proposals/2026-12-29-crianza-y-cuidado.md, etapa 1).

Es un observador puro: no toca el estado ni el azar. Vive en AgentCore para que el
checkpoint exacto lo guarde y al reanudar no se pierdan ni se repitan días.
"""
from __future__ import annotations

from dataclasses import dataclass

EDAD_ADULTA  = 15    # desde acá deja de ser dependiente (Agent.es_infante)
VINCULO_MIN  = 0.30  # vínculo desde el que un adulto cuenta como cercano al niño


@dataclass
class _Dias:
    observados:      int = 0  # días de infancia registrados (denominador de los de abajo)
    con_progenitor:  int = 0
    con_vinculo:     int = 0
    con_adulto:      int = 0


@dataclass
class FilaCohorte:
    """Fila de cohortes.csv. Los campos de muerte quedan vacíos si sigue con vida."""
    id: str
    nombre: str
    progenitor_a: str
    progenitor_b: str
    dia_nacimiento: int
    dia_muerte: int | None
    dias_vividos: int
    causa: str
    dia_muerte_progenitor_a: int | None
    dia_muerte_progenitor_b: int | None
    dias_infancia_observados: int
    dias_con_progenitor: int
    dias_con_vinculo: int
    dias_con_adulto: int


def cerca(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Mismo hexágono o uno vecino (coordenadas axiales)."""
    dq, dr = a[0] - b[0], a[1] - b[1]
    return max(abs(dq), abs(dr), abs(dq + dr)) <= 1


class RegistroCohortes:
    """`registrar_dia` una vez por día oficial; mira dónde está cada uno en ese momento."""

    def __init__(self) -> None:
        self._dias:  dict[str, _Dias] = {}
        self._desde: int = 0  # nacimientos de la prehistoria: usan otro calendario

    def sincronizar(self, birth_log: list[dict]) -> None:
        self._desde = len(birth_log)
        self._dias.clear()

    def registrar_dia(self, agents: dict, red, birth_log: list[dict]) -> None:
        adultos = [a for a in agents.values() if a.is_alive and not a.in_liminal and a.edad >= EDAD_ADULTA]
        for n in birth_log[self._desde:]:
            nino = agents.get(n["id"])
            if nino is None or not nino.is_alive or nino.in_liminal or nino.edad >= EDAD_ADULTA:
                continue
            d = self._dias.setdefault(nino.id, _Dias())
            cercanos = [a.id for a in adultos if cerca(a.posicion, nino.posicion)]
            d.observados     += 1
            d.con_adulto     += bool(cercanos)
            d.con_progenitor += n["padre_a"] in cercanos or n["padre_b"] in cercanos
            d.con_vinculo    += any(red.get_bond(nino.id, c) >= VINCULO_MIN for c in cercanos)

    def filas(self, dia: int, birth_log: list[dict], death_log: list[dict]) -> list[FilaCohorte]:
        muertes = {m["agent_id"]: m for m in death_log}

        def dia_muerte(aid: str) -> int | None:
            return muertes[aid]["dia"] if aid in muertes else None

        salida = []
        for n in birth_log[self._desde:]:
            fin = dia_muerte(n["id"])
            d   = self._dias.get(n["id"], _Dias())
            salida.append(FilaCohorte(
                id=n["id"], nombre=n["nombre"], progenitor_a=n["padre_a"], progenitor_b=n["padre_b"],
                dia_nacimiento=n["dia"], dia_muerte=fin,
                dias_vividos=(dia if fin is None else fin) - n["dia"],
                causa=muertes[n["id"]]["causa"] if fin is not None else "",
                dia_muerte_progenitor_a=dia_muerte(n["padre_a"]),
                dia_muerte_progenitor_b=dia_muerte(n["padre_b"]),
                dias_infancia_observados=d.observados, dias_con_progenitor=d.con_progenitor,
                dias_con_vinculo=d.con_vinculo, dias_con_adulto=d.con_adulto,
            ))
        return salida
