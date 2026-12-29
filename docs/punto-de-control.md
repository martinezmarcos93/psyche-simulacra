# Punto de control

<!-- PUNTO-DE-CONTROL -->
**Actualizado:** 2026-12-29

**Tarea actual:** aislamiento del mundo terminado en la rama local
`feat/aislamiento-simulacion` (sin push ni merge). Detalle en
`docs/decisions/ADR-002-aislamiento-del-mundo.md`.

**Próximo paso:** que Marcos apruebe el merge y elija la primera mejora. Recomendado:
crianza de los niños (hoy viven solos desde que nacen).

**Pendientes:**
- Probar el instalador en un Windows real (`packaging\build.bat`), incluido `hash_seed=0`.
- Capas del mapa: `docs/proposals/2026-11-14-mapa-observatorio-revision.md` (A y B).
- Intervenciones programadas (punto 3 de la propuesta WorldBox).

**Decisiones vigentes (15/11):** natalidad configurable, no cambiar defaults; modelo de
adicción, todavía no.

**Bloqueos:** ninguno.

**Notas:** suite completa ~50 min repartida en 3 procesos, con `PYTHONHASHSEED=0`; no hay
CI. Los checkpoints anteriores al 29/12 se reanudan de forma aproximada (se avisa).
<!-- /PUNTO-DE-CONTROL -->
