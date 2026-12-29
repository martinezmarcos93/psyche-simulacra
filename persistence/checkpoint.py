from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from core.runtime.aislamiento import parametros_del_entorno

from . import estado_exacto

if TYPE_CHECKING:
    from core.world import WorldCore
    from core.agents import AgentCore
    from .database import DatabaseManager

logger = logging.getLogger(__name__)

_KEEP_N_DEFAULT = 5
_CHECKPOINT_FIELDS = ("checkpoint_id", "dia_simulado", "agentes", "world", "reloj")


class CheckpointManager:
    """
    Guardado y carga atómica del estado completo de la simulación.

    Estrategia de escritura segura:
      1. Escribir a archivo temporal (.tmp)
      2. os.replace() al path final — atómico en POSIX y Windows 10+
      Resultado: nunca hay un checkpoint parcialmente escrito.
    """

    def __init__(
        self,
        checkpoint_dir: str = "data/checkpoints",
        db: DatabaseManager | None = None,
    ) -> None:
        self._dir = Path(checkpoint_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._db  = db

    # ── Guardado ──────────────────────────────────────────────────────────────

    def save(
        self,
        world:      WorldCore,
        agents:     AgentCore,
        clock_dict: dict,
        session_id: str = "",
        reason:     str = "auto",
    ) -> Path:
        """
        Serializa y guarda el estado completo.
        Devuelve el path del archivo escrito.
        """
        checkpoint_id = str(uuid.uuid4())
        dia           = clock_dict.get("dia_simulado", 0)
        hora          = clock_dict.get("hora_del_dia", 0)

        data = {
            "checkpoint_id":  checkpoint_id,
            "dia_simulado":   dia,
            "hora_simulada":  hora,
            "timestamp_real": datetime.now(timezone.utc).isoformat(),
            "session_id":     session_id,
            "razon":          reason,
            "reloj":          clock_dict,
            "world":          world.full_state_dict(),
            "agentes":        agents.to_dict(),
            "parametros":     parametros_del_entorno(),
        }
        exacto = estado_exacto.volcar(world, agents)
        data["estado_exacto"] = {
            "sha256": estado_exacto.sha256(exacto),
            "motor":  estado_exacto.huella_motor(),
        }

        filename   = f"checkpoint_{dia:05d}_{checkpoint_id[:8]}.json"
        final_path = self._dir / filename
        temp_path  = self._dir / f"_tmp_{checkpoint_id}.json"
        temp_exacto = self._dir / f"_tmp_{checkpoint_id}.estado"

        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, default=_json_default)
            temp_exacto.write_bytes(exacto)
            # El JSON va último: si existe, su estado exacto ya está completo
            os.replace(temp_exacto, ruta_exacta(final_path))
            os.replace(temp_path, final_path)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            temp_exacto.unlink(missing_ok=True)

        if self._db is not None:
            self._db.insert_checkpoint_meta({
                "checkpoint_id":  checkpoint_id,
                "dia_simulado":   dia,
                "hora_simulada":  hora,
                "timestamp_real": data["timestamp_real"],
                "session_id":     session_id,
                "razon":          reason,
                "archivo_json":   str(final_path),
            })

        return final_path

    # ── Carga ─────────────────────────────────────────────────────────────────

    def load_latest(self) -> dict:
        """Carga el checkpoint más reciente (ver list_checkpoints)."""
        return self.load(self.latest_path())

    def latest_path(self) -> Path:
        candidates = self.list_checkpoints()
        if not candidates:
            raise FileNotFoundError(
                f"No hay checkpoints en '{self._dir}'. Primera ejecución."
            )
        return candidates[0]

    def load(self, path: str | Path) -> dict:
        path = Path(path)
        ok, msg = self.verify(path)
        if not ok:
            raise ValueError(f"Checkpoint corrupto ({path}): {msg}")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def load_exacto(self, path: str | Path, data: dict) -> dict | None:
        """Mundo y agentes tal cual se guardaron, o None si no se puede garantizar."""
        meta    = data.get("estado_exacto")
        archivo = ruta_exacta(Path(path))
        if not meta or not archivo.is_file():
            motivo = "el checkpoint no trae el estado completo"
        elif meta.get("motor") != estado_exacto.huella_motor():
            motivo = "se guardó con otra versión del motor"
        else:
            datos = archivo.read_bytes()
            if estado_exacto.sha256(datos) == meta.get("sha256"):
                return estado_exacto.leer(datos)
            motivo = "el archivo de estado está dañado o fue modificado"
        logger.warning("Reanudación aproximada de %s: %s", path, motivo)
        print(f"  [Aviso] Reanudación APROXIMADA: {motivo}. La historia puede no ser "
              "la que habría seguido sin interrupción.", file=sys.stderr)
        return None

    # ── Verificación ─────────────────────────────────────────────────────────

    def verify(self, path: str | Path) -> tuple[bool, str]:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for field in _CHECKPOINT_FIELDS:
                if field not in data:
                    return False, f"campo faltante: {field}"
            if not isinstance(data.get("agentes", {}).get("agents"), list):
                return False, "agentes.agents debe ser una lista"
            if data["dia_simulado"] < 0:
                return False, "dia_simulado negativo"
            return True, "ok"
        except Exception as exc:
            return False, str(exc)

    # ── Gestión de archivos ───────────────────────────────────────────────────

    def list_checkpoints(self) -> list[Path]:
        return listar_checkpoints(self._dir)

    def prune(self, keep_n: int = _KEEP_N_DEFAULT) -> list[Path]:
        """Elimina los más antiguos, conservando los últimos keep_n."""
        all_cp  = self.list_checkpoints()
        to_delete = all_cp[keep_n:]
        for p in to_delete:
            p.unlink(missing_ok=True)
            ruta_exacta(p).unlink(missing_ok=True)
        return to_delete


# ── Archivos ──────────────────────────────────────────────────────────────────

def ruta_exacta(checkpoint: Path) -> Path:
    """Archivo con el estado completo que acompaña a un checkpoint JSON."""
    return checkpoint.with_suffix(".estado")


def listar_checkpoints(directorio: Path) -> list[Path]:
    """Del más nuevo al más viejo: por día y, en el mismo día, por hora de guardado.

    El nombre termina en un código al azar, así que no sirve para desempatar.
    """
    return sorted(Path(directorio).glob("checkpoint_*.json"),
                  key=lambda p: (p.name.split("_")[1], p.stat().st_mtime_ns), reverse=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _json_default(obj: object) -> object:
    if isinstance(obj, tuple):
        return list(obj)
    raise TypeError(f"No serializable: {type(obj)}")
