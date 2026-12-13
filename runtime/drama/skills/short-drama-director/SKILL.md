---
name: short-drama-director
description: Plan or revise AI short dramas with cinematic coverage, blocking, sound perspective, continuity and shot-by-shot generation briefs; diagnose native video, dubbed clips and final edits separately. Use for filmmaking plans and quality reviews, not arbitrary image generation.
---

# Short Drama Director

Use [film-grammar.md](references/film-grammar.md) to design the coverage. It is also the deployed studio planner's shared instruction source. Read [research.md](references/research.md) for the surveyed sources and the distinction between film technique and this studio's implementation.

Preserve explicit story requirements, named characters, dialogue, ending and user framing decisions. Actively invent unspecified connective action, supporting roles, locations and reactions when the user asks for dramatic expansion; identify material new plot as a proposal. Do not turn fidelity into a blanket prohibition on creative development. Propose a new shooting version rather than replacing saved media. A 60-second target is an editorial budget, not a mandate for twelve identical five-second talking heads.

Deliver a shooting plan with a dramatic beat, visible information/action, screen geography, shot size, blocking, camera motivation, visible actors, speaker/voice source, exact dialogue, per-line emotion and delivery (pace, emphasis, breath and pause) separate from actor voice identity, editorial duration, image prompt, motion prompt, sound intention and cut motivation. Distinguish an implemented tool feature from a technique merely proposed in the plan. Generate assets only within the user's requested scope and existing compute authorization.

For prop-heavy scenes, use the state-ledger and physical-contact guidance in film-grammar.md. Track image start state, video end state and justified transitions; distinguish script validation from observed image/video validation. Preserve source takes and prompts when creating a repair version.

For a review, preserve and compare three layers: native model A/V, voice-replaced/lip-edited clip, and assembled master. Save evidence per cut. Speech recognition and speaker embeddings do not certify lip sync. Audio replacement is not mouth editing. Measure timestamp and waveform alignment before attributing a mismatch to the model.

For this SCENE repository, the application reads the shared grammar through `runtime/drama/cinematography.py`. Editing the skill alone does not update a running server: test, deploy at a safe queue boundary, and verify the real UI. Preserve account ownership and project locks. Do not inspect unrelated hidden projects.
