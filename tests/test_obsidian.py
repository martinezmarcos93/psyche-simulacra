import os
import pytest
from core.agents.agent import Agent
from core.social.network import SocialNetwork
from core.social.collective_field import CollectiveField
from core.social.mythology import MythologyEngine, MythCrystal
from core.time import TimePoint
from core.simulation import SimulationRunner
from obsidian.writer import ObsidianWriter
from obsidian.sync import ObsidianSync

def test_obsidian_writer(tmp_path) -> None:
    vault_dir = tmp_path / "vault"
    writer = ObsidianWriter(vault_path=str(vault_dir))
    
    # Create dummy agent and social network
    agent = Agent(agent_id="moros", nombre="Moros", posicion=(1, 5), rol="monstruo")
    agent.humor = 0.40
    agent.energia = 0.65
    agent.ansiedad = 0.70
    agent.needs.hambre = 0.50
    agent.needs.fatiga = 0.35
    agent.needs.sed = 0.12
    agent.needs.sociabilidad = 0.80
    agent.episodic_log.append("Día 1: Se sintió solo en la oscuridad.")
    agent.episodic_log.append("Día 2: Soñó con un abismo profundo.")
    
    network = SocialNetwork()
    network.add_agent("moros")
    network.add_agent("kairos")
    network.set_bond("moros", "kairos", 0.75)
    network.entangle("moros", "kairos")
    
    writer.write_agent(agent, network)
    
    agent_file = vault_dir / "Personas" / "moros.md"
    assert agent_file.exists()
    
    content = agent_file.read_text(encoding="utf-8")
    assert "id: moros" in content
    assert "nombre: Moros" in content
    assert "posicion: [1, 5]" in content
    assert "Día 1: Se sintió solo en la oscuridad." in content
    assert "⚛️ Entrelazado" in content
    assert "▓" in content

def test_collective_and_mythology_writing(tmp_path) -> None:
    vault_dir = tmp_path / "vault"
    writer = ObsidianWriter(vault_path=str(vault_dir))
    
    field = CollectiveField()
    field.symbols["heroe"] = 0.80
    field.symbols["sombra"] = 0.70
    field.emotional_pressure = 0.45
    
    writer.write_collective_field(field)
    
    collective_file = vault_dir / "Colectivo" / "Inconsciente_Colectivo.md"
    assert collective_file.exists()
    content = collective_file.read_text(encoding="utf-8")
    assert "🌌 Inconsciente Colectivo" in content
    assert "Heroe" in content
    assert "▓" in content
    
    mythology = MythologyEngine()
    mythology.active_myths.append(MythCrystal(
        name="heroe_vs_monstruo",
        tipo="mito_moral",
        par=("heroe", "sombra"),
        active=True,
        day_crystallized=3,
        protagonista_id="kairos",
        antagonista_id="moros",
    ))
    
    agents = {
        "kairos": Agent(agent_id="kairos", nombre="Kairos", posicion=(2, 3)),
        "moros": Agent(agent_id="moros", nombre="Moros", posicion=(1, 5))
    }
    
    writer.write_mythology(mythology, agents)
    
    mythology_file = vault_dir / "Colectivo" / "Mitologia.md"
    assert mythology_file.exists()
    content_myth = mythology_file.read_text(encoding="utf-8")
    assert "Mito Activo: Héroe vs Monstruo" in content_myth
    assert "[[kairos]]" in content_myth
    assert "[[moros]]" in content_myth

def test_simulation_integration_sync(tmp_path) -> None:
    db_path = tmp_path / "sim.db"
    cp_dir = tmp_path / "checkpoints"
    vault_dir = tmp_path / "vault"
    
    # Initialize from the seeds file
    runner = SimulationRunner.new_session(
        seed_file="data/seeds/initial_personas.yaml",
        seed=123,
        db_path=str(db_path),
        checkpoint_dir=str(cp_dir)
    )
    runner.obsidian_sync = ObsidianSync(vault_path=str(vault_dir))
    
    # Persist a day
    runner.clock._tick = 24
    tp = runner.clock.now
    runner._persist_day(tp)
    
    # Check all documents are generated
    assert (vault_dir / "Personas").exists()
    assert (vault_dir / "Colectivo" / "Inconsciente_Colectivo.md").exists()
    assert (vault_dir / "Colectivo" / "Mitologia.md").exists()
    assert (vault_dir / "Meta" / "Simulacion_Log.md").exists()
    
    # Read global log
    sim_log_content = (vault_dir / "Meta" / "Simulacion_Log.md").read_text(encoding="utf-8")
    assert "Bitácora Global de la Simulación" in sim_log_content
