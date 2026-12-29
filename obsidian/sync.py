import sys
from pathlib import Path

from obsidian.writer import ObsidianWriter

# Señal de que un vault lo creó la simulación y, por lo tanto, puede vaciarlo.
MARCA_VAULT = ".psyche-vault"
_CARPETAS_GENERADAS = ("Personas", "Colectivo", "Colectivo/Leyendas", "Meta", "Tribus")


def preparar_vault_nuevo(vault_path: str) -> None:
    """Vacía las notas de la corrida anterior. Nunca toca un vault ajeno."""
    vault = Path(vault_path)
    marca = vault / MARCA_VAULT
    if not marca.exists():
        if vault.exists() and any(vault.iterdir()):
            raise RuntimeError(
                f"'{vault}' ya tiene contenido y no lo creó la simulación: no se toca. "
                f"Elegí otra carpeta o, si es de una corrida vieja, creá en ella un "
                f"archivo vacío llamado {MARCA_VAULT}."
            )
        vault.mkdir(parents=True, exist_ok=True)
        marca.write_text("Carpeta generada por PSYCHE SIMULACRA: cada corrida nueva "
                         "borra sus notas.\n", encoding="utf-8")
        return
    for sub in _CARPETAS_GENERADAS:
        for f in (vault / sub).glob("*.md"):
            try:
                f.unlink()
            except OSError as e:
                print(f"[new_session] vault cleanup error {f.name}: {e}", file=sys.stderr)


class ObsidianSync:
    """Escribe el estado diario de la simulación en el vault de Obsidian.

    Es de un solo sentido: los agentes nunca leen el vault.
    """
    def __init__(self, vault_path: str = "vault"):
        self.vault_path = vault_path
        self.writer = ObsidianWriter(vault_path)

    def sync_day(
        self,
        dia: int,
        agents: dict,
        social_network,
        collective_field,
        mythology_engine,
        death_log:     list,
        tribe_manager   = None,
        culture_engine  = None,
    ) -> None:
        """Saves the end-of-day simulation state to the Obsidian vault markdown documents."""
        # 1. Write each agent's individual markdown note (Personas/{agent_id}.md)
        for agent in agents.values():
            self.writer.write_agent(agent, social_network)

        # 2. Write global unconscious collective field state (Colectivo/Inconsciente_Colectivo.md)
        self.writer.write_collective_field(collective_field)

        # 3. Write myth crystallization states (Colectivo/Mitologia.md)
        self.writer.write_mythology(mythology_engine, agents)

        # 4. Write simulation event and death log timeline (Meta/Simulacion_Log.md)
        self.writer.write_simulation_log(death_log, dia)

        # 5. Write per-tribe files (Tribus/{tribe_id}.md)
        if tribe_manager is not None:
            self.writer.write_tribes(tribe_manager, agents, dia)

        # 6. Write culture material registry (Colectivo/Cultura_Material.md)
        if culture_engine is not None:
            self.writer.write_cultura(culture_engine, agents, dia)
