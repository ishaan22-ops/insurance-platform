# CLAUDE.md

This repository uses Specification-Driven Development. Before any task, read
`.claude/context.md` and every document it lists. Specialist agents live in
`.claude/agents/`.

@.claude/context.md

## Commands

```bash
pip install -r requirements-dev.txt && pip install -e shared
pytest services/customer-service          # one service
pytest                                     # everything (see pytest.ini)
ruff check . && ruff format --check .
```
