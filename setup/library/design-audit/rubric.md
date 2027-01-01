# Ten principles, 0 to 3

Changed from claude-mem's design-is skill (Apache-2.0) by way of oh-my-claudecode (MIT): principle and anchors joined, scoring rules moved to the design:audit playbook, and a missing dark mode no longer scores 0 by itself. Principles after Dieter Rams.
Anchors describe web screens. For a slide, document or print, use the nearest equivalent, say so in the evidence, and read #9 as file size and the reader's effort.
Any 0 means REDESIGN. Principles 2, 4 and 6 carry the design; when the only 0 is elsewhere and the total is 20 or more, verdict.py adds a note, so say that one principle decided it.

1. **Innovative** Does the design advance the form, or imitate? Innovation rides on technology and is never an end in itself.
   3: introduces a pattern not seen in five or more peer products and ships it with restraint. 2: refreshes an existing pattern with a clear improvement. 1: imitates competitors with minor variation. 0: copies a competitor's flow wholesale.
2. **Useful** Does it serve the primary task and disregard whatever detracts from it?
   3: the primary task completes in the fewest steps, with no decoy actions. 2: the task completes, but an adjacent surface adds steps. 1: the task needs unnecessary detours. 0: the primary task is not directly supported on the audited screen.
3. **Aesthetic** Is it well executed? Aesthetic quality affects the well-being of the user.
   3: spacing, type and colour obey one visible system with no orphan styles. 2: at most two minor inconsistencies. 1: three to five inconsistencies, or one jarring violation. 0: no visible system, or active visual noise.
4. **Understandable** Does the structure clarify the function, or is it self-explanatory at best?
   3: a first-time user names every primary control correctly. 2: one control needs a tooltip. 1: two or three controls are unclear, or jargon is present. 0: the primary action cannot be identified without help.
5. **Unobtrusive** Does it stay out of the way and leave room for the content?
   3: the chrome recedes and the content is the figure. 2: the chrome is visible but quiet. 1: decoration competes with the content. 0: the chrome dominates the content.
6. **Honest** Does it claim only what it is: no false promises, no manipulation, no inflated value?
   3: every claim, badge and label maps one to one to actual behaviour. 2: at most one minor inflation. 1: two or more inflations, or one dark pattern. 0: any deceptive flow (forced continuity, hidden cost, fake scarcity).
7. **Long-lasting** Will it still read as current in a few years, without trend markers?
   3: no dated trend markers; it would read as current in three years. 2: one dated marker. 1: two or three dated markers (skeuomorphic residue, fashionable gradients, trend typography). 0: the design reads as the trend of one specific year.
8. **Thorough** Are edges, empty states, errors, focus rings and motion considered down to the last detail?
   3: empty, loading, error, success, focus and disabled states are all present and considered. 2: one state is missing or rough. 1: two or three states are missing. 0: four or more states are missing, or the surface is an unstyled browser default.
9. **Environmentally friendly** Does it conserve resources: bundle weight, energy, attention and cognitive load?
   3: initial JavaScript under 100 KB, no idle animation, dark mode honoured, reduced motion respected. 2: under 500 KB, motion gated. 1: 500 KB to 2 MB, motion always on. 0: over 2 MB, or autoplaying video. No dark mode costs one point, never down to 0.
10. **As little design as possible** Less, but better: does it concentrate on the essentials?
   3: every element earns its place; removing any one breaks the task. 2: at most two removable elements. 1: three to five removable elements. 0: the page is dominated by decoration or by duplicated affordances.
