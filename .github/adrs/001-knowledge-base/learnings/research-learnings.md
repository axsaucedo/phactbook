# Learnings of the research phase

- 2026-12-24. A bare `joplin version` in the owner's shell opens his real profile, because the name is an alias. Survey tools with `type` first.
- 2026-12-24. The Joplin gate holds: 18 of 18 notes, rerun twice. The raw export silently leaves out trash, conflicts, notes without a notebook, unlinked attachments and unused tags, so the import needs the profile's own rows as a second reference.
- 2026-12-24. Joplin's command line import into a profile that has any notebook drops the notebooks of the export and puts every note in one. Every id is new on import. The way back must handle both on purpose.
- 2026-12-24. Backslash-n in a title becomes a line break on Joplin's import.
- 2026-12-24. Joplin's data API changes what it is given (coordinates, times before 1970) and downloads linked web images. Checks compare with what was stored, and made-up notes hold no web images.
