# Agent instructions

This repository hosts a Hugo blog (theme: `projektemacher-base`) plus its publishing
pipeline. When working on tasks here, read the skill referenced below whenever the
task matches its trigger; skills are plain markdown, portable across agent harnesses.

## Skills

| Skill | Path | Use when |
| --- | --- | --- |
| Inspect PDFs | [`skills/inspect-pdf/SKILL.md`](skills/inspect-pdf/SKILL.md) | Inspecting PDF files for layout errors or quality problems (overflowing text, blank pages, almost-empty pages, low-resolution images, broken links, unembedded fonts, missing text layer, metadata/conformance). Read-only inspection; default sweeps cover generated article PDFs under `docs/` (`<slug>.pdf` or legacy `article.pdf`, per the pipeline's `--pdf-name`); other PDFs only when explicitly requested. |
| Research art attribution | [`.opencode/skills/research-art-attribution/SKILL.md`](.opencode/skills/research-art-attribution/SKILL.md) | Identifying the artist of an unknown print or artwork from images, verifying attribution leads, documenting evidence in a post's `Research.md`. |

Read the referenced `SKILL.md` in full before starting a matching task; follow its
workflow steps and reporting conventions.
