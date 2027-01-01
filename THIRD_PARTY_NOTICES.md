# Third-party notices

`setup/library/vendor/` holds skill texts from the projects below, copied word for word at the commit shown. Each folder keeps the license and notice files of its project. `python3 tools/vendor_library.py` checks every copy against `setup/library/checksums.json`. The projects do not endorse workbench.

| Folder | Project | Commit | License | Files |
|---|---|---|---|---|
| `ponytail` | [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | c018488 | MIT | 5 |
| `caveman` | [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) | 95227c7 | Apache-2.0 | 7 |
| `pstack` | [cursor/plugins](https://github.com/cursor/plugins) | 6806285 | MIT | 77 |
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | 9675a05 | Apache-2.0 | 52 |
| `playground` | [anthropics/claude-plugins-official](https://github.com/anthropics/claude-plugins-official) | c9308d8 | Apache-2.0 | 8 |
| `anthropic-plugins` | [anthropics/claude-plugins-official](https://github.com/anthropics/claude-plugins-official) | c9308d8 | Apache-2.0 | 21 |
| `anthropic-skills` | [anthropics/skills](https://github.com/anthropics/skills) | 719bc4d | Apache-2.0 | 20 |
| `karpathy` | [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills) | 2c60614 | MIT (stated in README and plugin.json; the repository has no LICENSE file) | 1 |
| `superpowers` | [obra/superpowers](https://github.com/obra/superpowers) | 522986d | MIT | 24 |
| `mattpocock` | [mattpocock/skills](https://github.com/mattpocock/skills) | 558baad | MIT | 40 |
| `addyosmani` | [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | abeb209 | MIT | 64 |
| `spec-kit` | [github/spec-kit](https://github.com/github/spec-kit) | 571736d | MIT | 15 |
| `openspec` | [Fission-AI/OpenSpec](https://github.com/Fission-AI/OpenSpec) | 44db134 | MIT | 6 |
| `compound` | [EveryInc/compound-engineering-plugin](https://github.com/EveryInc/compound-engineering-plugin) | 8a3dd33 | MIT | 103 |
| `security-audit` | [cloudflare/security-audit-skill](https://github.com/cloudflare/security-audit-skill) | ff8913c | MIT | 23 |
| `autoresearch` | [uditgoenka/autoresearch](https://github.com/uditgoenka/autoresearch) | a85e349 | MIT | 21 |
| `hallmark` | [Nutlope/hallmark](https://github.com/Nutlope/hallmark) | 04977e1 | MIT | 102 |
| `taste` | [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | 033b4aa | MIT | 61 |
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | c5bf3c9 | MIT | 47 |
| `i-have-adhd` | [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd) | 658a9d0 | MIT | 2 |
| `omc` | [Yeachan-Heo/oh-my-claudecode](https://github.com/Yeachan-Heo/oh-my-claudecode) | 3531abc | MIT | 73 |
| `wshobson` | [wshobson/agents](https://github.com/wshobson/agents) | 6bd8827 | MIT | 16 |
| `ecc` | [affaan-m/ECC](https://github.com/affaan-m/ECC) | 229a81a | MIT | 59 |
| `harness` | [revfactory/harness](https://github.com/revfactory/harness) | 3d02ed3 | Apache-2.0 | 5 |
| `knowledge-work` | [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) | cda82fc | Apache-2.0 | 38 |
| `scientific-skills` | [K-Dense-AI/claude-scientific-skills](https://github.com/K-Dense-AI/claude-scientific-skills) | cf1d86a | MIT | 208 |
| `deep-research` | [Weizhena/Deep-Research-skills](https://github.com/Weizhena/Deep-Research-skills) | 6ce38f6 | MIT | 6 |

Inside `omc/design-audit`, the rubric and the handoff templates come from claude-mem `plugin/skills/design-is/SKILL.md` (Apache-2.0). `omc/agent-quality` is adapted from hermes-agent (MIT). See `omc/NOTICE`.

Ideas rewritten in our own code, no source text copied unless stated:

- `setup/library/stash.py`: the idea of keeping long output outside the conversation is known from [context-mode](https://github.com/mksglu/context-mode) (Elastic License 2.0). No code or text of it is included.
- `setup/skills/design/design_lint.py --taste`: rule ideas and rule ids follow [impeccable](https://github.com/pbakaus/impeccable) (Apache-2.0), rewritten in Python.
- `setup/hooks/workbench_mcp_trim.py`: the table form, the 20% floor and leaving error results alone follow `tool-output-compress-json.mjs` of [oh-my-claudecode](https://github.com/Yeachan-Heo/oh-my-claudecode) (MIT, Copyright (c) 2025 Yeachan Heo), which credits headroom (Apache-2.0). Rewritten in Python.
- `setup/library/design-audit/`: scorecard and verdict rule from claude-mem (Apache-2.0) through oh-my-claudecode (MIT), changed; see its `NOTICE.md`.
