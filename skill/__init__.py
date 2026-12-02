"""
OpenCode Multi-Agent Code Generation Skill
===========================================

This skill provides a multi-agent code generation system with:
- 6 specialized agent roles (Planner, Researcher, Worker, Critic, Optimizer, Aggregator)
- Parallel fan-out/fan-in execution
- Iterative refinement loops (Worker <-> Critic)
- NVIDIA models optimized for each role

Usage in OpenCode:
  /multi_agent_codegen:generate "Create a REST API for task management"
  /multi_agent_codegen:demo
  /multi_agent_codegen:list-agents
"""

from .commands import COMMANDS, SKILL_METADATA
from .handlers import (
    handle_generate,
    handle_demo, 
    handle_list_agents,
    generate_code,
    list_agents
)

__all__ = [
    "COMMANDS",
    "SKILL_METADATA", 
    "handle_generate",
    "handle_demo",
    "handle_list_agents",
    "generate_code",
    "list_agents"
]