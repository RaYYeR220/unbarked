# Development / held-out split

Prompts and harness settings were developed on three BAC-Bench cases only, chosen before any other case was run:

- `payload-puck-ghsa-65w6-pf7x-5g85` (Payload CMS plugin, TypeScript)
- `git-proxy-ghsa-39p2-8hq9-fwj6` (Express, JavaScript)
- `wger-ghsa-42cr-w2gr-m54q` (Django REST Framework, Python)

They are included in the headline recall over all 30 cases (same denominator as the paper) and marked; the held-out number excludes them. Prompts are frozen at the git tag `prompts-frozen` before the held-out runs.
