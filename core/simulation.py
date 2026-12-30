from __future__ import annotations

import atexit
import dataclasses
import json
import os
import signal
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from core.time import SimulationClock, TimePoint, ClockPriority
from core.world import WorldCore
from core.agents import AgentCore
from core.narrative.narrator import NarratorEngine
from core.metrics import EmergenceMetrics, MetricsExporter
from core.metrics.flujos import ContadorFlujos, mapeo_vivos
from core.metrics.exporter import _DEFAULT_DIR as _METRICS_DIR
from core.runtime.aislamiento import azar_python_fijo, parametros_del_entorno
from persistence import DatabaseManager, WriteBuffer, CheckpointManager, SessionLog
from obsidian.sync import ObsidianSync, preparar_vault_nuevo

if TYPE_CHECKING:
    from core.runtime.event_bus import EventBus

_DEFAULT_DB          = "data/db/simulation.db"
_DEFAULT_CHECKPOINTS = "data/checkpoints"
_DEFAULT_VAULT       = os.environ.get("VAULT_PATH", "vault")
_CHECKPOINT_EVERY    = int(os.environ.get("CHECKPOINT_INTERVAL", "10"))  # días simulados


def _avisar_azar() -> None:
    if not azar_python_fijo():
        print("  [Aviso] PYTHONHASHSEED no está fijo: esta historia no se podrá repetir "
              "con la misma semilla. Usá main.py, scripts/ o PYTHONHASHSEED=0.", file=sys.stderr)


def _avisar_parametros(guardados: dict | None) -> None:
    """Avisa si la corrida se reanuda con parámetros distintos a los que tenía."""
    if guardados is None:
        return
    ahora = parametros_del_entorno()
    cambios = [f"{k}: {guardados.get(k, 'default')} → {ahora.get(k, 'default')}"
               for k in sorted({*guardados, *ahora}) if guardados.get(k) != ahora.get(k)]
    if cambios:
        print(f"  [Aviso] Parámetros distintos a los guardados: {'; '.join(cambios)}",
              file=sys.stderr)


class SimulationRunner:
    """
    Orquestador principal — une SimulationClock, WorldCore, AgentCore y persistencia.

    Siempre usar los constructores de clase:
        SimulationRunner.new_session(seed_file)   ← primera ejecución
        SimulationRunner.resume()                 ← reanudar desde checkpoint
    """

    def __init__(
        self,
        seed:           int = 42,
        db_path:        str = _DEFAULT_DB,
        checkpoint_dir: str = _DEFAULT_CHECKPOINTS,
        vault_path:     str = _DEFAULT_VAULT,
    ) -> None:
        self.clock  = SimulationClock(start_dia=0, start_hora=6)
        self.world  = WorldCore(seed=seed)
        self.agents = AgentCore(self.world, seed=seed)
        self.db     = DatabaseManager(db_path=db_path)
        self.buffer = WriteBuffer(self.db)
        self.cp_mgr = CheckpointManager(checkpoint_dir=checkpoint_dir, db=self.db)
        self.session = SessionLog(self.db)
        self.obsidian_sync      = ObsidianSync(vault_path=vault_path)
        self.narrator           = NarratorEngine(vault_path=vault_path)
        self.emergence_metrics  = EmergenceMetrics()
        self.metrics_exporter   = MetricsExporter()
        self.contador_flujos    = ContadorFlujos()

        self._last_cp_dia:  int = -1
        self._cp_pendiente: str | None = None  # se guarda al terminar el tick
        self._death_cursor: int = 0

        # Estado interno para detección de eventos narrativos
        self._prev_tribe_ids:    set[str]       = set()
        self._last_cronica_dia:  dict[str, int] = {}
        self._prev_myth_keys:    set[str]       = set()

        # Evolution Fase 2: EventBus opcional (conectado por PsycheRuntime)
        self._event_bus: EventBus | None = None
        # Prehistoria silenciosa: suprime BD, narrativa y Obsidian
        self._in_prehistory: bool = False

        # Experimento EDEN: evita reescribir data/metrics/eden_event.json en
        # cada día posterior al switch (el evento no cambia una vez ocurrido).
        self._eden_event_persisted: bool = False

        # NO se llama _wire_handlers() aquí — se llama desde los constructores de clase

    # ── Wiring ───────────────────────────────────────────────────────────────

    def _wire_handlers(self) -> None:
        """Registra todos los handlers en el clock actual."""
        self.clock.on_tick(self.world.on_tick,  priority=ClockPriority.WORLD)
        self.clock.on_day(self.world.on_day,    priority=ClockPriority.WORLD)

        self.clock.on_tick(self.agents.on_tick, priority=ClockPriority.AGENT)
        self.clock.on_day(self.agents.on_day,   priority=ClockPriority.AGENT)

        self.clock.on_season_change(self.world.on_season_change,  priority=ClockPriority.WORLD)
        self.clock.on_season_change(self.agents.on_season_change, priority=ClockPriority.AGENT)

        self.clock.on_tick(self._persist_tick, priority=ClockPriority.PERSISTENCE)
        self.clock.on_day(self._persist_day,   priority=ClockPriority.PERSISTENCE)

        self.clock.on_tick_end(self._guardar_pendiente)

        atexit.register(self._emergency_save)

    # ── Evolution: EventBus y prehistoria ────────────────────────────────────

    def attach_bus(self, bus: "EventBus") -> None:
        """Conecta el EventBus del PsycheRuntime (Fase 2). Opcional — headless funciona sin él."""
        self._event_bus = bus

    def run_prehistory(self, n_days: int = 30) -> None:
        """
        Ejecuta N días silenciosos antes del día 0 oficial.
        No escribe en BD, no genera narrativa, no sincroniza vault.
        El estado resultante (bonds, mitos, tribus) es el punto de partida real.
        """
        narrator_orig = self.narrator.enabled
        self.narrator.enabled = False
        self._in_prehistory   = True
        try:
            self.run(n_days=n_days)
        finally:
            self.narrator.enabled = narrator_orig
            self._in_prehistory   = False
            self.clock._tick = 0
            self._prev_tribe_ids.clear()
            self._last_cronica_dia.clear()
            self._prev_myth_keys.clear()
            self._death_cursor = len(self.agents.death_log)  # las muertes previas no van a la BD
            self._last_cp_dia  = -1
            # Lo ocurrido en la prehistoria no cuenta como flujo del día 1.
            self._sincronizar_flujos()
            self.agents.cohortes.sincronizar(self.agents.birth_log)

    def _sincronizar_flujos(self) -> None:
        self.contador_flujos.sincronizar(
            mapeo_vivos(self.agents.agents, self.agents.tribe_manager),
            self.agents.birth_log, self.agents.death_log,
        )

    # ── Persistencia per-tick y per-día ──────────────────────────────────────

    def _persist_tick(self, tp: TimePoint) -> None:
        if self._in_prehistory:
            return
        snap = self.world.current_snapshot
        if snap is None:
            return
        self.buffer.add_climate({
            "dia":           tp.dia_simulado,
            "hora":          tp.hora_del_dia,
            "temperatura":   snap.temperatura,
            "precipitacion": snap.precipitacion,
            "luminosidad":   snap.luminosidad,
            "estacion":      snap.estacion,
            "evento":        snap.evento_climatico,
            "survival_risk": snap.survival_risk,
            "mood_modifier": snap.mood_modifier,
        })

    def _persist_day(self, tp: TimePoint) -> None:
        if self._in_prehistory:
            return
        dia = tp.dia_simulado

        # Muertes nuevas — inmediatas a la BD
        death_log  = self.agents.death_log
        new_deaths = death_log[self._death_cursor:]
        if new_deaths:
            self.buffer.record_deaths(new_deaths)
            for _ in new_deaths:
                self.session.record_death()
                self.agents.collective_field.absorb_event("muerte", intensity=1.0)
            self._death_cursor = len(death_log)

        # Snapshots de agentes y escenario (buffered)
        self.buffer.add_agent_snapshots(dia, self.agents.snapshot_all())
        if self.world.current_snapshot is not None:
            self.buffer.add_scenario(dia, self.world.current_snapshot)

        self.session.record_day()

        # Eventos narrativos (Fase 3)
        self._queue_narrative_events(dia, new_deaths)

        # Métricas de emergencia (Fase 5)
        day_m = self.emergence_metrics.compute_day(
            dia=dia,
            agents=self.agents.agents,
            tribe_manager=self.agents.tribe_manager,
            collective_field=self.agents.collective_field,
            culture_engine=self.agents.culture_engine,
            nomos=self.agents.nomos,
        )
        flujo = self.contador_flujos.registrar_dia(
            dia, mapeo_vivos(self.agents.agents, self.agents.tribe_manager),
            self.agents.birth_log, self.agents.death_log,
        )
        day_m = dataclasses.replace(day_m, **flujo.columnas())
        self.metrics_exporter.record_tribus(flujo.por_tribu)
        self.metrics_exporter.record(day_m)
        self.agents.cohortes.registrar_dia(
            self.agents.agents, self.agents.social_network, self.agents.birth_log,
        )
        if dia % 10 == 0:
            self.metrics_exporter.flush()
            self._exportar_cohortes(dia)

        # Experimento EDEN: persistir el evento del switch una sola vez, el
        # día que ocurre (AgentCore.eden_event no cambia después — ver
        # Nomos.disable()/_trigger_eden_switch).
        if self.agents.eden_event is not None and not self._eden_event_persisted:
            self._persist_eden_event(self.agents.eden_event)
            self._eden_event_persisted = True

        # Sincronizar con el vault de Obsidian (Fase 8)
        if not self._in_prehistory:
            self.obsidian_sync.sync_day(
                dia=dia,
                agents=self.agents.agents,
                social_network=self.agents.social_network,
                collective_field=self.agents.collective_field,
                mythology_engine=self.agents.mythology_engine,
                death_log=self.agents.death_log,
                tribe_manager=self.agents.tribe_manager,
                culture_engine=self.agents.culture_engine,
            )

        # F3: exportar crónica cultural cada 100 días
        if dia > 0 and dia % 100 == 0:
            try:
                self.obsidian_sync.writer.write_cronica(
                    self.agents.tribe_manager, dia, n_events=50
                )
            except Exception:
                pass  # No interrumpir la sim si falla la crónica

        # Checkpoint automático cada N días
        if dia > 0 and dia % _CHECKPOINT_EVERY == 0 and dia != self._last_cp_dia:
            self._last_cp_dia = dia
            # A mitad del tick el mundo está incompleto: guardar ahora haría que
            # al reanudar se repitiera el día.
            self._cp_pendiente = f"auto_dia_{dia}"
        elif len(self.buffer) >= 200:
            self.buffer.flush()

    def _exportar_cohortes(self, dia: int) -> None:
        self.metrics_exporter.write_cohortes(
            self.agents.cohortes.filas(dia, self.agents.birth_log, self.agents.death_log)
        )

    def _guardar_pendiente(self) -> None:
        if self._cp_pendiente is not None:
            razon, self._cp_pendiente = self._cp_pendiente, None
            self._save_checkpoint(reason=razon)

    def _persist_eden_event(self, eden_event: dict) -> None:
        """Escribe data/metrics/eden_event.json con el acto de desafío que
        disparó el switch — una sola vez (ver _persist_day)."""
        out_dir = Path(_METRICS_DIR)
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "eden_event.json", "w", encoding="utf-8") as f:
            json.dump(eden_event, f, indent=2, ensure_ascii=False)

    def _emit_narrative(self, tipo: str, dia: int, tribe_id: str | None, data: dict) -> None:
        """Emite evento narrativo: por el bus si está disponible, directo al narrator si no."""
        if self._event_bus is not None:
            from core.runtime.event_types import NarrativeRequestEvent
            self._event_bus.emit(NarrativeRequestEvent(tipo=tipo, dia=dia, tribe_id=tribe_id, data=data))
        else:
            if tipo == "fundacion":
                self.narrator.on_new_tribe(tribe_id or "", dia, data)
            elif tipo == "cronica":
                self.narrator.on_cronica_day(tribe_id or "", dia, data)
            elif tipo == "elegia":
                self.narrator.on_death(data.get("agent_id", ""), dia, data)
            elif tipo == "profecia":
                self.narrator.on_myth_crystallized(tribe_id or "", dia, data)

    def _queue_narrative_events(self, dia: int, new_deaths: list[dict]) -> None:
        """Detecta eventos relevantes y los encola en el narrador."""
        tm      = self.agents.tribe_manager
        terrain = self.world.terrain
        agents  = self.agents.agents

        # 1. Nuevas tribus detectadas (mito fundacional)
        current_tribe_ids = set(tm.tribes.keys())
        for tribe_id in current_tribe_ids - self._prev_tribe_ids:
            member_ids = tm.tribes.get(tribe_id, [])
            alive      = [agents[aid] for aid in member_ids if aid in agents and agents[aid].is_alive]
            nombres    = [a.nombre for a in alive]
            arquetipo  = alive[0].archetypes.dominant() if alive else "heroe"
            # Bioma dominante
            bioma_counts: dict[str, int] = {}
            for a in alive:
                hx = terrain.get(*a.posicion)
                if hx:
                    bioma_counts[hx.biome] = bioma_counts.get(hx.biome, 0) + 1
            bioma = max(bioma_counts, key=bioma_counts.__getitem__) if bioma_counts else "tierra desconocida"
            lf = tm.local_fields.get(tribe_id)
            simbolos = lf.symbols if lf else {}
            self._emit_narrative("fundacion", dia, tribe_id, {
                "tribe_name": tm.get_tribe_display_name(tribe_id, agents),
                "nombres":    nombres,
                "bioma":      bioma,
                "arquetipo":  arquetipo,
                "simbolos":   dict(simbolos),
            })
        self._prev_tribe_ids = current_tribe_ids

        # 2. Crónica periódica por tribu (cada 100 días)
        for tribe_id, member_ids in tm.tribes.items():
            last = self._last_cronica_dia.get(tribe_id, -100)
            if dia - last >= 100:
                self._last_cronica_dia[tribe_id] = dia
                alive = [agents[aid] for aid in member_ids if aid in agents and agents[aid].is_alive]
                arquetipo   = alive[0].archetypes.dominant() if alive else "heroe"
                lf          = tm.local_fields.get(tribe_id)
                presion     = lf.emotional_pressure if lf else 0.0
                simbolo_dom = max(lf.symbols, key=lf.symbols.__getitem__) if lf and lf.symbols else "sombra"
                # Eventos recientes: últimas muertes + nacimientos del log
                eventos = [
                    f"Muerte de {d['nombre']} (día {d['dia']}, {d['causa']})"
                    for d in self.agents.death_log[-10:]
                    if d.get("agent_id") in set(member_ids)
                ] + [
                    f"Nacimiento de {b['nombre']} (día {b['dia']})"
                    for b in self.agents.birth_log[-5:]
                    if b.get("padre_a") in set(member_ids) or b.get("padre_b") in set(member_ids)
                ]
                self._emit_narrative("cronica", dia, tribe_id, {
                    "tribe_name":  tm.get_tribe_display_name(tribe_id, agents),
                    "dia_inicio":  last + 1,
                    "n_miembros":  len(alive),
                    "arquetipo":   arquetipo,
                    "presion":     presion,
                    "simbolo_dom": simbolo_dom,
                    "eventos":     eventos,
                })

        # 3. Elegías para muertes de figuras prominentes (arquetipo dominante > 0.70)
        for death in new_deaths:
            aid  = death.get("agent_id", "")
            dead = agents.get(aid)
            if dead is None:
                continue
            raw  = dead.archetypes.dominant()
            attr = "self_" if raw == "self" else raw
            val  = getattr(dead.archetypes, attr, 0.0)
            if val >= 0.70:
                tribe_id = tm.get_tribe_id(aid)
                self._emit_narrative("elegia", dia, tribe_id, {
                    "nombre":     dead.nombre,
                    "edad":       dead.edad,
                    "causa":      death.get("causa", "causas desconocidas"),
                    "arquetipo":  raw,
                    "tribe_name": tm.get_tribe_display_name(tribe_id, agents) if tribe_id else "sin tribu",
                    "memorias":   dead.episodic_log[-5:],
                    "agent_id":   aid,
                })

        # 4. Profecías por cristalización de mitos (global y locales)
        all_myth_engines = [
            (None, self.agents.mythology_engine)
        ] + [
            (tid, me) for tid, me in tm.local_myths.items()
        ]
        for tribe_id, myth_engine in all_myth_engines:
            for myth in myth_engine.active_myths:
                if not myth.active:
                    continue
                key = f"{tribe_id or 'global'}_{myth.day_crystallized}"
                if key in self._prev_myth_keys:
                    continue
                self._prev_myth_keys.add(key)
                hero_id    = myth.protagonista_id
                monster_id = myth.antagonista_id
                hero_name  = agents[hero_id].nombre if hero_id and hero_id in agents else "el Elegido"
                mon_name   = agents[monster_id].nombre if monster_id and monster_id in agents else "la Sombra"
                t_id       = tribe_id or (tm.get_tribe_id(hero_id) if hero_id else None)
                lf         = tm.local_fields.get(t_id) if t_id else self.agents.collective_field
                self._emit_narrative("profecia", dia, t_id or "global", {
                    "tribe_name":    tm.get_tribe_display_name(t_id, agents) if t_id else "el Campo Global",
                    "arquetipo":     "heroe",
                    "heroe_nombre":  hero_name,
                    "antagonista":   mon_name,
                    "presion":       lf.emotional_pressure if lf else 0.0,
                    "simbolos":      dict(lf.symbols) if lf else {},
                })

    def _save_checkpoint(self, reason: str = "auto") -> Path:
        self.buffer.flush()
        path = self.cp_mgr.save(
            world      = self.world,
            agents     = self.agents,
            clock_dict = self.clock.to_dict(),
            session_id = self.session.session_id,
            reason     = reason,
        )
        self.cp_mgr.prune(keep_n=5)
        return path

    # ── Ejecución ─────────────────────────────────────────────────────────────

    def run(self, n_days: int | None = None) -> None:
        """
        Inicia el reloj y bloquea hasta completar n_days o hasta Ctrl+C.
        Si n_days es None, corre indefinidamente.
        """
        if n_days is not None:
            target_dia = self.clock.to_dict().get("dia_simulado", 0) + n_days
            done = [False]

            def _stopper(tp: TimePoint) -> None:
                if not done[0] and tp.dia_simulado >= target_dia:
                    done[0] = True
                    self.clock.shutdown()

            self.clock.on_day(_stopper, priority=ClockPriority.STOPPER)

        # Parar si todos mueren
        def _extinction_check(tp: TimePoint) -> None:
            if self.alive_count == 0:
                print(f"\n[💀] EXTINCIÓN TOTAL detectada en el Día {tp.dia_simulado}. Deteniendo simulación.")
                self.clock.shutdown()
        
        self.clock.on_day(_extinction_check, priority=ClockPriority.EXTINCTION)

        self.narrator.start()
        restaurar_sigint = self._ctrl_c_ordenado()
        try:
            self.clock.start()
        except KeyboardInterrupt:
            pass
        finally:
            restaurar_sigint()
            self._shutdown_gracefully()

    def _ctrl_c_ordenado(self):
        """El primer Ctrl+C termina el tick en curso; el segundo corta ya."""
        if threading.current_thread() is not threading.main_thread():
            return lambda: None
        previo = signal.getsignal(signal.SIGINT)

        def _parar(signum, frame) -> None:
            signal.signal(signal.SIGINT, previo)
            self.clock.shutdown()

        signal.signal(signal.SIGINT, _parar)
        return lambda: signal.signal(signal.SIGINT, previo)

    def shutdown(self) -> None:
        self.clock.shutdown()

    # ── Cierre limpio ─────────────────────────────────────────────────────────

    def _shutdown_gracefully(self) -> None:
        # 1. Checkpoint primero — antes de cualquier operación que pueda bloquearse
        try:
            self.buffer.flush()
            if self.clock.en_tick:
                print("[shutdown] corte a mitad de un tick: se conserva el último "
                      "checkpoint consistente", file=sys.stderr)
            else:
                self.cp_mgr.save(
                    world      = self.world,
                    agents     = self.agents,
                    clock_dict = self.clock.to_dict(),
                    session_id = self.session.session_id,
                    reason     = "shutdown",
                )
            self.session.close(
                dia_actual = self.clock.to_dict().get("dia_simulado", 0),
                razon      = "normal",
            )
        except Exception as e:
            print(f"[shutdown] checkpoint/session error: {e}", file=sys.stderr)
        # 2. Narrador — puede tardar; el checkpoint ya está seguro
        try:
            self.narrator.drain(timeout=60)
            self.narrator.stop()
        except Exception as e:
            print(f"[shutdown] narrator error: {e}", file=sys.stderr)
        try:
            self.metrics_exporter.flush()
            self.metrics_exporter.export_summary()
            self._exportar_cohortes(self.current_dia)
        except Exception as e:
            print(f"[shutdown] metrics error: {e}", file=sys.stderr)

    def _emergency_save(self) -> None:
        if self.clock.en_tick:
            return  # estado a medio cambiar: vale más el último checkpoint
        try:
            self._save_checkpoint(reason="emergency")
        except Exception:
            try:
                self.buffer.flush()
            except Exception:
                pass

    # ── Constructores de clase ────────────────────────────────────────────────

    @classmethod
    def new_session(
        cls,
        seed_file:      str = "data/seeds/initial_personas.yaml",
        seed:           int = 42,
        db_path:        str = _DEFAULT_DB,
        checkpoint_dir: str = _DEFAULT_CHECKPOINTS,
        vault_path:     str = _DEFAULT_VAULT,
    ) -> SimulationRunner:
        """Crea una nueva simulación desde el archivo de semillas."""
        _avisar_azar()
        # Primero el vault: si es ajeno se corta antes de borrar nada
        preparar_vault_nuevo(vault_path)

        # Limpiar base de datos vieja
        db_file = Path(db_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)
        if db_file.exists():
            try:
                db_file.unlink()
                Path(f"{db_path}-wal").unlink(missing_ok=True)
                Path(f"{db_path}-shm").unlink(missing_ok=True)
            except Exception as e:
                raise RuntimeError(f"No se pudo limpiar la DB anterior: {e}") from e

        # Limpiar checkpoints viejos
        cp_path = Path(checkpoint_dir)
        if cp_path.exists():
            for f in [*cp_path.glob("checkpoint_*.json"), *cp_path.glob("checkpoint_*.estado")]:
                try:
                    f.unlink()
                except Exception as e:
                    print(f"[new_session] checkpoint cleanup error {f.name}: {e}", file=sys.stderr)

        runner = cls(seed=seed, db_path=db_path, checkpoint_dir=checkpoint_dir, vault_path=vault_path)
        runner.agents = AgentCore.from_yaml(seed_file, runner.world, seed=seed)
        runner._wire_handlers()
        runner.session.start(dia_inicio=0)
        return runner

    @classmethod
    def resume(
        cls,
        checkpoint_path: str | None = None,
        db_path:         str = _DEFAULT_DB,
        checkpoint_dir:  str = _DEFAULT_CHECKPOINTS,
        vault_path:      str = _DEFAULT_VAULT,
    ) -> SimulationRunner:
        """Reanuda desde el checkpoint más reciente (o uno específico)."""
        _avisar_azar()
        tmp_cp = CheckpointManager(checkpoint_dir=checkpoint_dir)
        path   = Path(checkpoint_path) if checkpoint_path else tmp_cp.latest_path()
        data   = tmp_cp.load(path)
        exacto = tmp_cp.load_exacto(path, data)
        _avisar_parametros(data.get("parametros"))

        # El seed del mundo está guardado en data["world"]["seed"]
        seed = data.get("world", {}).get("seed", 42)

        runner = cls(seed=seed, db_path=db_path, checkpoint_dir=checkpoint_dir, vault_path=vault_path)

        # Restaurar clock con el día/hora del checkpoint
        runner.clock = SimulationClock.from_dict(data["reloj"])

        if exacto is not None:
            runner.world  = exacto["world"]
            runner.agents = exacto["agents"]
        else:
            # Checkpoint viejo o de otro motor: reconstrucción aproximada desde el JSON
            runner.world.restore_from_state_dict(data["world"])
            runner.agents = AgentCore.from_dict(data["agentes"], runner.world)

        # La conexión que los tenía de viaje ya no existe: vuelven a este mundo
        for agent in runner.agents.agents.values():
            agent.in_liminal = False

        # Re-wiring con el clock y agents restaurados
        runner._wire_handlers()

        dia_inicio = data.get("dia_simulado", 0)
        runner._last_cp_dia  = dia_inicio
        runner._death_cursor = len(runner.agents.death_log)
        runner._sincronizar_flujos()
        runner.session.start(
            dia_inicio = dia_inicio,
            session_id = data.get("session_id"),
        )
        return runner

    # ── Estado ────────────────────────────────────────────────────────────────

    @property
    def alive_count(self) -> int:
        return self.agents.alive_count()

    @property
    def current_dia(self) -> int:
        return self.clock.to_dict().get("dia_simulado", 0)

    def status_line(self) -> str:
        d = self.clock.to_dict()
        return (
            f"Día {d.get('dia_simulado', 0):>4} | "
            f"Hora {d.get('hora_del_dia', 0):>2} | "
            f"{d.get('estacion', '?'):>10} | "
            f"Vivos: {self.alive_count}/{len(self.agents.agents)}"
        )
