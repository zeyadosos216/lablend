# Bonus: AI agent and MCP integration (self-check)

Maps the bonus guide (CSE363 Project Bonus, §7 grading and §9 self-check) to what is in this repository. "Measured" means a script produced the result against the deployed stack (`docs/evidence/mcp-server.md`, 2026-12-05). **"Open" items cannot be proven from files: someone has to run them and record the result in the log at the bottom.**

## Rubric mapping

| Component (marks) | Requirement | Where it is met | Status |
|---|---|---|---|
| MCP server design and deployment (3) | ≥ 3 tools on real data, read and write, typed schemas, remote HTTPS, Streamable HTTP | `mcp_server/server.py`: 9 tools (6 read, 3 write), each with a description and a typed schema (README table); single endpoint `/mcp` behind Caddy on 443 with a Let's Encrypt certificate; tools call the app API, never the database | Measured |
| AI agent behavior (2) | tool-calling loop, tools discovered from the MCP server, multi-step task | `app/lablend/agent.py`: `tools/list` on every message, no hard-coded tool; max 8 steps; tool calls shown on the Assistant page; scripted-model test `tests/agent_offline_test.py` 9/9 (2 chained calls) | Loop measured with a scripted model. Live run with a real model measured 2026-12-19 (Gemini free tier, `evidence/agent-live-run.md`) |
| Security (2) | token auth, input validation, per-user protection, no secrets in repo | Bearer token checked before any MCP message (401 otherwise); read/write token scopes; ownership enforced by the app API with the caller's token; validation in the MCP server and the app; calls logged with a token fingerprint only; `.env` ignored, `.env.example` committed; secret scan of the repo found nothing | Measured (`mcp_test.py` 22/22) |
| Portability (2) | same server from Claude (custom connector) and Codex | Connector steps and Codex `config.toml` snippet in the README; server uses the standard `Authorization: Bearer` header | Both measured 2026-12-19: Codex (`evidence/codex-run.md`) and the Claude connector (`evidence/claude-connector-run.md`) |
| README, diagram, demo video (1) | complete, reproducible, consistent with what is deployed | README bonus section (tools, schemas, variables, token, Claude and Codex steps, troubleshooting); `docs/diagrams/bonus-architecture.png` and `architecture-v2.png`; `docs/demo-script.md` §2 | Done: captioned video `Videos/LabLend_MCP_Bonus_Video.mp4` in the submission (1:12), built from the recorded runs of 2026-12-19 below |

## Final self-check (guide §9)

- [x] At least 3 tools, including read and create/update (9 tools; 3 write)
- [x] Each tool has a name, description and typed input schema
- [x] Deployed over HTTPS on port 443, Streamable HTTP (`https://lablend.duckdns.org/mcp`)
- [x] Requests without a valid token rejected (401 with and without a header; shown by `14-inspect-mcp.sh` and in the video)
- [x] Tools scoped per user, inputs validated on the server
- [x] Agent discovers tools from the MCP server and chains calls (scripted model) — live model run done 2026-12-19 (Gemini free tier)
- [x] Same server works from the app, Claude and Codex (all three on 2026-12-19)
- [x] README with setup, deployment, Claude steps and the Codex snippet
- [x] Architecture diagram (`docs/diagrams/bonus-architecture.png`)
- [x] Demo video (`LabLend_MCP_Bonus_Video.mp4`: agent multi-step task, Claude connector, Codex, 401 rejections, server log)
- [x] No secrets committed; `.env.example` provided

## Before recording or demonstrating

1. Start the lab, refresh `~/.aws/credentials`, run `bash scripts/aws/03-ec2.sh`. If the Elastic IP is not in use, point the DuckDNS name at the new public IP: Claude connects from Anthropic's cloud and needs the public HTTPS URL to resolve.
2. Set the agent key without typing it on a command line: `bash scripts/aws/13-agent-key.sh` (Gemini free key from aistudio.google.com/apikey; already set on the server since 2026-12-19, the `.env` on the EBS volume keeps it).
3. Create the tokens (site menu → **API tokens**): one **read-only** token for Claude, one for Codex. Copy them straight into the connector header and the `LABLEND_MCP_TOKEN` variable, off camera.
4. Run `python tests/mcp_test.py https://lablend.duckdns.org https://lablend.duckdns.org/mcp` as a pre-flight (needs `DEMO_PASSWORD`).
5. Follow `docs/demo-script.md` §2: app agent → Claude → Codex → rejected request → server log. Tool calls must be visible; hide tokens (blur the token field and the header value).
6. Claude connector limits: a free Claude account allows one custom connector; on Team/Enterprise only an Owner can add one. To change a connector, remove it and add it again.
7. After the demo, revoke the demo tokens and clean up AWS (`99-teardown.sh`).

## Live-run log (fill in; do not copy numbers from other runs)

| Date | Client | Prompt | Tools called (in order) | Result | Who / evidence (video time, screenshot) |
|---|---|---|---|---|---|
| 2026-12-19 | In-app agent, live model `gemini-3.5-flash-lite` (Gemini free tier) | "Is an Arduino kit free tomorrow from 14:00 to 16:00? If it is, book it for my robotics project." then "Please cancel booking 30" | `search_equipment` → `check_availability` → `create_booking`; then `cancel_booking` | booking #30 approved in 2.9 s, then cancelled | [`evidence/agent-live-run.md`](evidence/agent-live-run.md) (page + server logs); shown in the video |
| 2026-12-19 | Claude custom connector (claude.ai, Sonnet 5.5, read-only token) | "using lablend who am i and which oscilloscopes are available" | `whoami` → `search_equipment` | Nour Adel, student, read-only; 3 oscilloscopes listed | [`evidence/claude-connector-run.md`](evidence/claude-connector-run.md) + screenshot; shown in the video |
| 2026-12-19 | Codex CLI 0.160.1 (`codex exec`, read-only token) | whoami, then search_equipment for "oscilloscope" | `whoami` → `search_equipment` | acts as Nour (student, read); 3 oscilloscopes found | [`evidence/codex-run.md`](evidence/codex-run.md) (output + server log); shown in the video |
| 2026-12-19 | `tests/mcp_test.py` (no header; invalid token) | `initialize` | none (rejected before any tool) | 401 and 401; full test 22/22 | [`evidence/codex-run.md`](evidence/codex-run.md); shown in the video |
