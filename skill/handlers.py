#!/usr/bin/env python3
"""
Command handlers for the multi_agent_codegen OpenCode skill.
These are invoked by OpenCode when commands are executed.
"""
import json
import sys
import os
import asyncio
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum
import uuid

# Add skill directory to path
SKILL_DIR = Path(__file__).parent
sys.path.insert(0, str(SKILL_DIR))
sys.path.insert(0, str(SKILL_DIR / "scripts"))

try:
    from pipeline_config import read_models
    MODELS = read_models()
except Exception:  # pragma: no cover - a partial install still has to import
    MODELS = {}


def model_for(agent: str) -> str:
    """Resolve an agent's model from models.yaml (the single source of truth)."""
    return MODELS.get(agent, "unconfigured")


class AgentRole(Enum):
    PLANNER = "planner"
    RESEARCHER = "researcher"
    WORKER = "worker"
    CRITIC = "critic"
    OPTIMIZER = "optimizer"
    TESTER = "tester"
    AGGREGATOR = "aggregator"
    ACCEPTOR = "acceptor"


@dataclass
class Subtask:
    id: str
    description: str
    type: str
    dependencies: List[str] = field(default_factory=list)
    parallel: bool = True
    assigned_role: str = "worker"


@dataclass
class ExecutionContext:
    task_id: str
    original_request: str
    plan: Optional[Dict] = None
    research_results: Dict[str, Any] = field(default_factory=dict)
    worker_outputs: Dict[str, Any] = field(default_factory=dict)
    critic_reviews: Dict[str, Any] = field(default_factory=dict)
    optimized_outputs: Dict[str, Any] = field(default_factory=dict)
    verification: Optional[Dict] = None
    final_output: Optional[Dict] = None
    iteration: int = 0


async def call_agent(agent_name: str, prompt: str, model: str, temperature: float, max_tokens: int) -> Dict:
    """
    Call an OpenCode subagent. In practice, this would use OpenCode's subagent API.
    For now, we simulate the agent call with structured output.
    """
    # This is a placeholder - in real OpenCode, you'd use:
    # from opencode import subagent
    # result = await subagent.run(agent_name, prompt)
    
    print(f"[AGENT:{agent_name}] Calling {model}...")
    
    # Simulate agent response based on role
    responses = {
        "planner": {
            "subtasks": [
                {"id": "models", "description": "Implement core data models and interfaces", "type": "implementation", "dependencies": [], "parallel": True},
                {"id": "services", "description": "Implement business logic layer", "type": "implementation", "dependencies": ["models"], "parallel": True},
                {"id": "api", "description": "Implement API endpoints", "type": "implementation", "dependencies": ["models", "services"], "parallel": False},
                {"id": "tests", "description": "Write integration tests", "type": "testing", "dependencies": ["api"], "parallel": True}
            ],
            "interfaces": {"data_models": "Defined in models", "service_layer": "Defined in services", "api_contracts": "Defined in api"}
        },
        "researcher": {
            "findings": ["Use Pydantic for validation", "FastAPI for API layer", "SQLAlchemy 2.0 for ORM", "pytest-asyncio for async tests"],
            "patterns": {"repository": "Repository pattern", "di": "FastAPI Depends", "errors": "Custom exceptions"},
            "libraries": ["pydantic", "fastapi", "sqlalchemy", "pytest"],
            "considerations": ["Async DB ops", "Connection pooling", "Input validation"]
        },
        "worker": {
            "files": {"models.py": "# Data models", "services.py": "# Business logic", "api.py": "# API endpoints", "tests.py": "# Unit tests"},
            "notes": ["Type hints throughout", "Comprehensive docstrings", "Coding standards followed"]
        },
        "critic": {
            "scores": {"correctness": 8, "security": 9, "performance": 7, "maintainability": 8, "test_coverage": 9},
            "issues": [{"severity": "medium", "message": "Consider connection pooling"}, {"severity": "low", "message": "Add email validation"}],
            "suggestions": ["Add caching layer", "Use batch operations"],
            "approved": True,
            "overall_score": 8.2
        },
        "optimizer": {
            "files": {"models.py": "# Optimized models", "services.py": "# Optimized with caching", "api.py": "# Optimized API", "tests.py": "# Enhanced tests"},
            "optimizations": ["Redis caching", "Connection pooling", "Query optimization", "Response compression"],
            "benchmarks": {"before": {"latency_p99": "245ms", "throughput": "120 req/s"}, "after": {"latency_p99": "89ms", "throughput": "340 req/s"}}
        },
        "tester": {
            "status": "pass",
            "commands": [{"cmd": "pytest -q", "exit": 0, "summary": "42 passed"}],
            "failures": [],
            "fixed": [],
            "log_excerpt": ""
        },
        "acceptor": {
            "done": True,
            "missing": [],
            "route": None,
            "notes": "Every requested capability is present and tested."
        },
        "aggregator": {
            "project_structure": {
                "src/": ["models.py", "services.py", "api.py", "main.py"],
                "tests/": ["test_models.py", "test_services.py", "test_api.py", "benchmarks.py"],
                "docs/": ["README.md", "API.md", "ARCHITECTURE.md"],
                "config/": ["settings.py", "database.py", "cache.py"],
                "requirements.txt": "pydantic==2.5.0\nfastapi==0.104.0\nsqlalchemy==2.0.0\npytest==7.4.0\nredis==5.0.0"
            },
            "documentation": "Complete API docs and architecture guide",
            "deployment": "Dockerfile and docker-compose.yml included"
        }
    }
    
    return responses.get(agent_name, {"output": f"Mock output from {agent_name}"})


async def run_planner(request: str, context: ExecutionContext) -> Dict:
    """Run the planner agent"""
    prompt = f"""Analyze this coding task and create a detailed implementation plan:

REQUEST: {request}

Output a JSON plan with subtasks, dependencies, and parallelization strategy."""
    
    result = await call_agent("planner", prompt, 
        model_for("planner"), 0.3, 4096)
    context.plan = result
    return result


async def run_researchers(context: ExecutionContext, num_workers: int = 3) -> Dict:
    """Run researcher agents in parallel for each subtask"""
    if not context.plan:
        return {}
    
    subtasks = context.plan.get("subtasks", [])
    research_tasks = [st for st in subtasks if st.get("parallel", True)]
    
    results = {}
    for i, subtask in enumerate(research_tasks):
        researcher_id = f"researcher_{i % num_workers}"
        prompt = f"""Research best practices for this subtask:

SUBTASK: {subtask['description']}
TYPE: {subtask['type']}
CONTEXT: {json.dumps(context.plan, indent=2)}

Output findings, patterns, libraries, and considerations as JSON."""
        
        result = await call_agent(researcher_id, prompt,
            model_for("researcher"), 0.4, 4096)
        results[subtask['id']] = result
    
    context.research_results = results
    return results


async def run_workers_with_refinement(context: ExecutionContext, num_workers: int = 4, num_critics: int = 3, max_iterations: int = 2) -> Dict:
    """Run workers with iterative critic refinement loop"""
    if not context.plan:
        return {}
    
    subtasks = context.plan.get("subtasks", [])
    current_outputs = {}
    
    for iteration in range(max_iterations + 1):
        context.iteration = iteration
        print(f"\n=== Refinement Iteration {iteration} ===")
        
        # Workers implement/refine
        for i, subtask in enumerate(subtasks):
            worker_id = f"worker_{i % num_workers}"
            
            if iteration == 0:
                prompt = f"""Implement this subtask:

SUBTASK: {subtask['description']}
TYPE: {subtask['type']}
RESEARCH: {json.dumps(context.research_results.get(subtask['id'], {}), indent=2)}
PLAN: {json.dumps(context.plan, indent=2)}

Output complete code files as JSON."""
            else:
                prev_code = current_outputs.get(subtask['id'], {})
                review = context.critic_reviews.get(subtask['id'], {})
                prompt = f"""Refine this implementation based on critic feedback:

SUBTASK: {subtask['description']}
PREVIOUS CODE: {json.dumps(prev_code, indent=2)}
CRITIC FEEDBACK: {json.dumps(review, indent=2)}

Output improved code files as JSON."""
            
            result = await call_agent(worker_id, prompt,
                model_for("worker"), 0.5, 8192)
            current_outputs[subtask['id']] = result
            context.worker_outputs[f"{subtask['id']}_iter{iteration}"] = result
        
        if iteration >= max_iterations:
            break
        
        # Critics review
        all_approved = True
        for i, subtask in enumerate(subtasks):
            critic_id = f"critic_{i % num_critics}"
            prompt = f"""Review this code implementation:

CODE: {json.dumps(current_outputs[subtask['id']], indent=2)}
SUBTASK: {subtask['description']}
ITERATION: {iteration}

Output scores (1-10), issues, suggestions, and approval as JSON."""
            
            result = await call_agent(critic_id, prompt,
                model_for("critic"), 0.2, 4096)
            context.critic_reviews[subtask['id']] = result
            
            if not result.get("approved", False):
                all_approved = False
        
        if all_approved:
            print("All code approved by critics, stopping refinement early")
            break
    
    return current_outputs


async def run_optimizers(context: ExecutionContext, worker_outputs: Dict, num_workers: int = 2) -> Dict:
    """Run optimizers on the best implementations"""
    optimized = {}
    
    for i, (subtask_id, output) in enumerate(worker_outputs.items()):
        optimizer_id = f"optimizer_{i % num_workers}"
        review = context.critic_reviews.get(subtask_id, {})
        
        prompt = f"""Optimize this implementation:

CODE: {json.dumps(output, indent=2)}
CRITIC REVIEW: {json.dumps(review, indent=2)}
FOCUS: performance, memory, scalability, maintainability

Output optimized code files and benchmarks as JSON."""
        
        result = await call_agent(optimizer_id, prompt,
            model_for("optimizer"), 0.3, 8192)
        optimized[subtask_id] = result
        context.optimized_outputs[subtask_id] = result
    
    return optimized


async def run_tester(context: ExecutionContext, optimized_outputs: Dict) -> Dict:
    """Run the verification gate over the optimized output"""
    prompt = f"""Verify the optimized project. Run build, tests and lint.

PROJECT FILES: {json.dumps(optimized_outputs, indent=2)}
ORIGINAL REQUEST: {context.original_request}

Output a pass/fail report as JSON with the commands, the failures and the log excerpt."""

    result = await call_agent("tester", prompt,
        model_for("tester"), 0.1, 4096)
    context.verification = result
    return result


async def run_aggregator(context: ExecutionContext, optimized_outputs: Dict) -> Dict:
    """Run aggregator to produce final deliverable"""
    prompt = f"""Combine all optimized components into final deliverable:

OPTIMIZED COMPONENTS: {json.dumps(optimized_outputs, indent=2)}
ORIGINAL REQUEST: {context.original_request}
PLAN: {json.dumps(context.plan, indent=2)}

Output complete project structure, tests, docs, and deployment files as JSON."""
    
    result = await call_agent("aggregator", prompt,
        model_for("aggregator"), 0.2, 4096)
    context.final_output = result
    return result


async def generate_code(request: str, config: Dict) -> Dict:
    """Main generation pipeline"""
    task_id = str(uuid.uuid4())[:8]
    print(f"Starting code generation task: {task_id}")
    print(f"Request: {request}")
    
    context = ExecutionContext(task_id=task_id, original_request=request)
    
    # Phase 1: Planning
    print("\n=== Phase 1: Planning ===")
    await run_planner(request, context)
    
    # Phase 2: Research
    print("\n=== Phase 2: Research ===")
    await run_researchers(context, config.get("parallel", {}).get("researcher_workers", 3))
    
    # Phase 3: Implementation with Refinement
    print("\n=== Phase 3: Implementation & Refinement ===")
    worker_outputs = await run_workers_with_refinement(
        context,
        config.get("parallel", {}).get("worker_workers", 4),
        config.get("parallel", {}).get("critic_workers", 3),
        config.get("refinement", {}).get("max_iterations", 2)
    )
    
    # Phase 4: Optimization
    print("\n=== Phase 4: Optimization ===")
    optimized = await run_optimizers(context, worker_outputs, config.get("parallel", {}).get("optimizer_workers", 2))
    
    # Phase 5: Verification
    print("\n=== Phase 5: Verification ===")
    verification = await run_tester(context, optimized)
    if verification.get("status") != "pass":
        print("Verification failed:")
        for failure in verification.get("failures", []):
            print(f"  - {failure.get('file')}: {failure.get('message')}")
    
    # Phase 6: Aggregation
    print("\n=== Phase 6: Aggregation ===")
    final = await run_aggregator(context, optimized)
    
    print(f"\nCode generation completed for task: {task_id}")
    
    # Save output
    output_dir = Path(config.get("output", {}).get("output_dir", ".opencode/multi_agent_output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    
    output_file = output_dir / f"{task_id}_result.json"
    serializable = {
        "task_id": task_id,
        "request": request,
        "plan": context.plan,
        "research": context.research_results,
        "implementation": context.worker_outputs,
        "optimized": context.optimized_outputs,
        "verification": context.verification,
        "final": context.final_output
    }
    with open(output_file, 'w') as f:
        json.dump(serializable, f, indent=2, default=str)
    
    print(f"Results saved to: {output_file}")
    
    return serializable


def list_agents():
    """List all configured agents"""
    agents = [
        {"role": "Planner", "model": model_for("planner"), "workers": 1, "temp": 0.3},
        {"role": "Researcher", "model": model_for("researcher"), "workers": 3, "temp": 0.4},
        {"role": "Worker", "model": model_for("worker"), "workers": 4, "temp": 0.5},
        {"role": "Critic", "model": model_for("critic"), "workers": 3, "temp": 0.2},
        {"role": "Optimizer", "model": model_for("optimizer"), "workers": 2, "temp": 0.3},
        {"role": "Tester", "model": model_for("tester"), "workers": 1, "temp": 0.1},
        {"role": "Aggregator", "model": model_for("aggregator"), "workers": 1, "temp": 0.2},
        {"role": "Acceptor", "model": model_for("acceptor"), "workers": 1, "temp": 0.0},
    ]
    
    print("\nConfigured Agents:")
    print("-" * 90)
    for a in agents:
        print(f"  {a['role']:20} | {a['model']:50} | Workers: {a['workers']} | Temp: {a['temp']}")
    print("-" * 90)


def load_config() -> Dict:
    """Load skill configuration"""
    config_path = SKILL_DIR / "skill.yaml"
    import yaml
    with open(config_path) as f:
        skill_config = yaml.safe_load(f)
    return skill_config.get("config", {})


# Command handlers
def handle_generate(args: List[str]):
    """Handle generate command"""
    if not args:
        print("Usage: /multi_agent_codegen:generate <request>")
        return
    
    request = " ".join(args)
    config = load_config()
    
    asyncio.run(generate_code(request, config))


def handle_demo(args: List[str]):
    """Handle demo command"""
    request = "Create a REST API for a task management system with users, projects, and tasks. Include authentication, CRUD operations, and proper error handling."
    config = load_config()
    
    asyncio.run(generate_code(request, config))


def handle_list_agents(args: List[str]):
    """Handle list-agents command"""
    list_agents()


if __name__ == "__main__":
    # Allow running as script for testing
    if len(sys.argv) < 2:
        print("Usage: python handlers.py <command> [args...]")
        sys.exit(1)
    
    command = sys.argv[1]
    args = sys.argv[2:]
    
    if command == "generate":
        handle_generate(args)
    elif command == "demo":
        handle_demo(args)
    elif command == "list-agents":
        handle_list_agents(args)
    else:
        print(f"Unknown command: {command}")