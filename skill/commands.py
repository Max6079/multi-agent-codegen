"""
OpenCode command definitions for multi_agent_codegen skill.
These are loaded by OpenCode when the skill is activated.
"""

# Command definitions for OpenCode
COMMANDS = {
    "multi_agent_codegen:generate": {
        "description": "Generate code using the multi-agent system with parallel execution and iterative refinement",
        "usage": "/multi_agent_codegen:generate <request>",
        "examples": [
            '/multi_agent_codegen:generate "Create a REST API for task management with users, projects, tasks"',
            '/multi_agent_codegen:generate "Build a GraphQL API for e-commerce with products, orders, payments"',
            '/multi_agent_codegen:generate "Implement a real-time chat backend with WebSockets and message history"'
        ],
        "handler": "handlers.handle_generate",
        "args": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1
        }
    },
    "multi_agent_codegen:demo": {
        "description": "Run a demonstration of the multi-agent code generation system",
        "usage": "/multi_agent_codegen:demo",
        "handler": "handlers.handle_demo",
        "args": {"type": "array", "items": {"type": "string"}}
    },
    "multi_agent_codegen:list-agents": {
        "description": "List all configured agents, their models, and parallel worker counts",
        "usage": "/multi_agent_codegen:list-agents",
        "handler": "handlers.handle_list_agents",
        "args": {"type": "array", "items": {"type": "string"}}
    }
}

# Skill metadata for OpenCode
SKILL_METADATA = {
    "name": "multi_agent_codegen",
    "version": "1.0.0",
    "description": "Multi-agent code generation with parallel fan-out/fan-in and iterative refinement using NVIDIA models",
    "commands": list(COMMANDS.keys()),
    "subagents": [
        "planner",
        "researcher", 
        "worker",
        "critic",
        "optimizer",
        "aggregator"
    ]
}