# Punto de control

<!-- PUNTO-DE-CONTROL -->
**Actualizado:** 2026-12-29

**Tarea actual:** aislamiento del mundo en `main` y en GitHub (`6304fb4`, ADR-002). Plan de
crianza (`docs/proposals/2026-12-29-crianza-y-cuidado.md`): etapas 0 (congelados) y 1
(`cohortes.csv`) hechas en la rama local `feat/cuidado`, sin push ni merge.

**Próximo paso:** OK de Marcos al merge de `feat/cuidado`; después, etapa 2 (cuidado).

**Pendientes:**
- Probar el instalador en un Windows real (`packaging\build.bat`), incluido `hash_seed=0`.
- Capas del mapa: `docs/proposals/2026-11-14-mapa-observatorio-revision.md` (A y B).
- Intervenciones programadas (punto 3 de la propuesta WorldBox).

**Decisiones vigentes (15/11):** natalidad configurable, no cambiar defaults; modelo de
adicción, todavía no.

**Bloqueos:** ninguno.

**Notas:** correr la suite con `NARRATIVE_ENABLED=0 PYTHONHASHSEED=0`: sin eso, Ollama genera textos y
tarda ~50 min en vez de pocos minutos. No hay CI. Los checkpoints anteriores al 29/12 se reanudan de forma aproximada (se avisa).
<!-- /PUNTO-DE-CONTROL -->
