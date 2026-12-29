"""
persistence/estado_exacto.py — Copia fiel del mundo y sus agentes.

El JSON del checkpoint es legible pero parcial: no guarda los sueños, el azar de
la mayoría de los subsistemas ni el experimento Edén. Reanudar solo desde ahí
cambia la historia. Este archivo acompaña al JSON y conserva el estado completo.

Usa pickle con una lista cerrada de clases: un archivo manipulado no puede
ejecutar código.
"""
from __future__ import annotations

import hashlib
import io
import pickle
import sys
from functools import lru_cache
from pathlib import Path

_RAIZ_CORE = Path(__file__).resolve().parent.parent / "core"

_PERMITIDAS: frozenset[tuple[str, str]] = frozenset({
    ("builtins", "set"), ("builtins", "frozenset"),
    ("builtins", "complex"),
    ("collections", "deque"), ("collections", "defaultdict"),
    ("collections", "OrderedDict"), ("collections", "Counter"),
    ("random", "Random"),
})

_NUMPY = {
    "_reconstruct", "ndarray", "dtype", "scalar", "_frombuffer",
    "__randomstate_ctor", "__generator_ctor", "__bit_generator_ctor",
    "PCG64", "SeedSequence", "__pyx_unpickle_SeedSequence",
}


class EstadoNoConfiable(Exception):
    """El archivo de estado contiene algo que no pertenece a la simulación."""


class _Lector(pickle.Unpickler):
    def find_class(self, module: str, name: str):
        if "." not in name:
            if (module, name) in _PERMITIDAS:
                return super().find_class(module, name)
            raiz = module.split(".")[0]
            if raiz == "numpy" and name in _NUMPY:
                return super().find_class(module, name)
            if raiz == "core" or module.startswith("networkx.classes."):
                obj = super().find_class(module, name)
                if isinstance(obj, type) and obj.__module__.startswith(("core.", "networkx.classes.")):
                    return obj
        raise EstadoNoConfiable(f"clase no permitida: {module}.{name}")


def volcar(world: object, agents: object) -> bytes:
    """Mundo y agentes van juntos: comparten referencias entre sí."""
    return pickle.dumps({"world": world, "agents": agents}, protocol=5)


def leer(datos: bytes) -> dict:
    return _Lector(io.BytesIO(datos)).load()


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


@lru_cache(maxsize=1)
def huella_motor() -> str:
    """Identifica la versión del motor: un estado exacto solo vale para la misma."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).stat()
        return f"exe:{exe.st_size}:{int(exe.st_mtime)}"
    h = hashlib.sha256()
    for f in sorted(_RAIZ_CORE.rglob("*.py")):
        h.update(f.relative_to(_RAIZ_CORE).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()
