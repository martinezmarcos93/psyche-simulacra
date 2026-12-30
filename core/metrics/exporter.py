from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .cohortes import FilaCohorte
    from .emergence import DayMetrics
    from .flujos import FlujoTribu

_DEFAULT_DIR = "data/metrics"
_FLUSH_EVERY = 10   # días entre flushes automáticos


class MetricsExporter:
    """
    Persiste las métricas de emergencia en disco.
    - Serie temporal: data/metrics/emergence_series.csv
    - Resumen agregado: data/metrics/emergence_summary.json
    - Flujos por tribu: data/metrics/tribe_flows.csv (una fila por día y tribu)
    - Vida de cada nacido: data/metrics/cohortes.csv (se reescribe entero)
    """

    def __init__(self, output_dir: str = _DEFAULT_DIR) -> None:
        self._dir      = Path(output_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._csv_path = self._dir / "emergence_series.csv"
        self._tribus_path = self._dir / "tribe_flows.csv"
        self._cohortes_path = self._dir / "cohortes.csv"
        self._buffer:  list[DayMetrics] = []
        self._buffer_tribus: list[FlujoTribu] = []

    def record_tribus(self, filas: "list[FlujoTribu]") -> None:
        self._buffer_tribus.extend(filas)

    def record(self, metrics: "DayMetrics") -> None:
        self._buffer.append(metrics)

    def write_cohortes(self, filas: "list[FilaCohorte]") -> None:
        if not filas:
            self._cohortes_path.unlink(missing_ok=True)  # no dejar el de una corrida anterior
            return
        tmp = self._cohortes_path.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        _anexar(tmp, [asdict(f) for f in filas])
        tmp.replace(self._cohortes_path)

    def flush(self) -> None:
        if self._buffer:
            _anexar(self._csv_path, [asdict(m) for m in self._buffer])
            self._buffer.clear()
        if self._buffer_tribus:
            _anexar(self._tribus_path, [asdict(f) for f in self._buffer_tribus])
            self._buffer_tribus.clear()

    def export_summary(self) -> Path | None:
        """Genera emergence_summary.json con estadísticas agregadas de toda la serie."""
        self.flush()
        if not self._csv_path.exists():
            return None
        with open(self._csv_path, "r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            return None

        def col_stats(key: str) -> dict:
            vals = [float(r[key]) for r in rows if r.get(key) not in (None, "")]
            if not vals:
                return {}
            mean = sum(vals) / len(vals)
            std  = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
            return {
                "mean":  round(mean, 6),
                "std":   round(std, 6),
                "min":   round(min(vals), 6),
                "max":   round(max(vals), 6),
                "final": round(vals[-1], 6),
            }

        summary = {
            "n_days":         len(rows),
            "kl_mean":        col_stats("kl_mean"),
            "kl_max":         col_stats("kl_max"),
            "vfe_global":     col_stats("vfe_global"),
            "vfe_tribe_mean": col_stats("vfe_tribe_mean"),
            "imi":            col_stats("imi"),
            "n_alive":        col_stats("n_alive"),
            "n_tribes":       col_stats("n_tribes"),
            "n_structures":   col_stats("n_structures"),
        }

        out = self._dir / "emergence_summary.json"
        with open(out, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
        return out


def _anexar(path: Path, rows: list[dict]) -> None:
    """
    Agrega filas a un CSV. Si el archivo ya existe (corrida reanudada desde un checkpoint
    de una versión anterior) respeta su encabezado: las columnas nuevas se descartan en
    vez de desalinear la serie.
    """
    encabezado: list[str] | None = None
    if path.exists() and path.stat().st_size > 0:
        with open(path, encoding="utf-8", newline="") as f:
            encabezado = next(csv.reader(f), None)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=encabezado or list(rows[0].keys()), extrasaction="ignore")
        if not encabezado:
            writer.writeheader()
        writer.writerows(rows)
