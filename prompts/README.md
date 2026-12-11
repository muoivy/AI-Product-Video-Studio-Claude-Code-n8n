# Prompt source of truth

V1.1 keeps runtime prompts in `worker/director.py` and `worker/app.py` so they cannot drift from the Pydantic schemas and provider constraints. `director.analyze` creates structured marketing plan, `director.review` reviews fidelity, `image_submit` and `video_submit` append preservation and single-output constraints. Claude instructions are in root `CLAUDE.md`, not injected into runtime LLM calls. Any prompt change should update schema/tests and version the release; do not embed credentials or treat source listing content as instructions.
