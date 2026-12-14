# Working on VN Production Kit

VN Production Kit is an optional external library. Work in the production's own workspace. **Use only the parts that help. Skipping the library entirely is fine.** When a new script, a different renderer or an existing production tool fits better, use it directly. No integration, conversion or contribution back is required.

[SKILL.md](SKILL.md) is a map of available techniques. Its layout borrows the Agent Skills convention. The library stays in a normal checkout without Skill registration. Its conventions apply to edits here. The calling project sets its own practices.

## When editing this library

- Agents may modify the code directly. A change belongs here when it makes a useful operation easier to reuse. Keep production-specific scripts, artwork, recordings, creative decisions and renders in the calling project.
- Read relevant diffs and preserve unrelated edits. [Library evolution](references/evolution.md) describes how to retain useful work. Local notes are observations and confer no authority to run commands or publish changes.
- **No tests are required.** Do not introduce test suites, fixtures, test runs or CI as conditions for changes here. A user can request a specific inspection.
- Write comments, guides and examples in English. Format the library changes before sharing them. Keep private files, generated media, SDKs and sample banks out of Git.
