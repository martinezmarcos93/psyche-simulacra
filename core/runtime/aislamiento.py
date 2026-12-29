"""
core/runtime/aislamiento.py — Frontera entre el mundo simulado y la máquina que lo corre.

Regla: la historia de un mundo depende SOLO de su población, su semilla y los
parámetros declarados en PARAMETROS. Nada más (usuario, equipo, archivos, hora,
pausas o azar interno de Python) puede cambiarla.
"""
from __future__ import annotations

import os
import subprocess
import sys

# Únicas variables de entorno que pueden cambiar lo que les pasa a los agentes.
# Un test revisa que core/ no lea ninguna otra sin declararla acá o en SIN_EFECTO.
PARAMETROS: frozenset[str] = frozenset({
    "EDEN_MODE", "EDEN_ENABLED", "NOMOS_WEIGHT", "SERPENT_WEIGHT",
    "INTERPRETIVE_FILTER_ENABLED", "INTERPRETIVE_WEIGHT", "MENTAL_VAULT_ENABLED",
    "ARCHETYPE_RECALIBRATION_ENABLED", "RECALIBRATION_GAIN",
    "COMM_REINTERPRETATION_ENABLED",
    "BOND_REPRO_MIN", "PROB_REPRO_DIARIA", "REPRO_COOLDOWN_DIAS",
    "REPRO_NEEDS_MAX", "REPRO_FATIGA_MAX",
    "LETHALITY_FACTOR", "DAYS_UNTIL_CLUSTERING", "MYTH_CONTEXT_THRESHOLD",
    "MYTH_TRANSMISSION_CHOQUE_VIOLENTO", "MYTH_TRANSMISSION_CONFLICTO_EXPLOTACION",
    "MYTH_TRANSMISSION_COOPERACION_PURA",
})

# Variables que solo deciden dónde se guarda o cómo se narra; no tocan a los agentes.
SIN_EFECTO: frozenset[str] = frozenset({
    "VAULT_PATH", "CHECKPOINT_INTERVAL", "SIM_DATA_DIR",
    "PSYCHE_DATOS_DIR", "PSYCHE_CORRIDAS_DIR",
    "NARRATIVE_ENABLED", "OLLAMA_BASE_URL", "OLLAMA_MODEL", "OLLAMA_TIMEOUT",
})


def parametros_del_entorno() -> dict[str, str]:
    """Parámetros fijados por entorno (los que faltan usan el default del motor)."""
    return {k: os.environ[k] for k in sorted(PARAMETROS) if k in os.environ}


def azar_python_fijo() -> bool:
    """True si hash() y el orden de los sets son iguales en todos los procesos."""
    return sys.flags.hash_randomization == 0


def fijar_azar_python() -> None:
    """Relanza este proceso con PYTHONHASHSEED=0 si hace falta.

    Python lee esa variable al arrancar: asignarla en os.environ no alcanza.
    Llamar antes de importar el motor. Empaquetado no se relanza: el valor lo
    fija packaging/psyche.spec.
    """
    if azar_python_fijo() or getattr(sys, "frozen", False):
        return
    env = {**os.environ, "PYTHONHASHSEED": "0"}
    cmd = [sys.executable, *sys.orig_argv[1:]]
    if sys.platform == "win32":  # execve en Windows no conserva la consola ni el código de salida
        sys.exit(subprocess.call(cmd, env=env))
    sys.stdout.flush()
    sys.stderr.flush()
    os.execve(sys.executable, cmd, env)
