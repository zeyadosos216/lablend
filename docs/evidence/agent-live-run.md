# In-app agent: live run with a real model

Date: 2026-12-19, deployed commit `e3a3fb5` on https://lablend.duckdns.org (EC2).
Model: **`gemini-3.5-flash-lite`** through the Gemini API free tier (`AGENT_PROVIDER=openai`, OpenAI-compatible
endpoint). Signed in as the demo student Nour Adel; the request went through the website's Assistant page
(`POST /assistant`), exactly as a user sends it.

## Multi-step task (2.9 s end to end)

Prompt: *"Is an Arduino kit free tomorrow from 14:00 to 16:00? If it is, book it for my robotics project."*

The model chained three tools that it discovered from the MCP server (`tools/list`), each call made with the
student's own "In-app assistant" token. What the Assistant page showed (tool name, arguments, status, timing, result):

```text
Is an Arduino kit free tomorrow from 14:00 to 16:00? If it is, book it for my robotics project.
search_equipment
{"query": "Arduino"}
ok · 37 ms
[{"id": 5, "name": "Arduino Uno Starter Kit #1", "category": "microcontroller", "location": "Embedded Lab C-105", "status": "available", "high_value": false}, {"id": 6, "name": "Arduino Uno Starter Kit #2", "category": …
check_availability
{"start": "2026-12-20T14:00", "equipment_id": 5, "end": "2026-12-20T16:00"}
ok · 37 ms
{
"equipment_id": 5,
"equipment_name": "Arduino Uno Starter Kit #1",
"available": true,
"reason": null,
"conflicts": []
}
create_booking
{"start": "2026-12-20T14:00", "end": "2026-12-20T16:00", "equipment_id": 5, "purpose": "robotics project"}
ok · 36 ms
{
"id": 30,
"equipment_id": 5,
"equipment_name": "Arduino Uno Starter Kit #1",
"student": "Nour Adel",
"start_at": "2026-12-20T14:00:00+02:00",
"end_at": "2026-12-20T16:00:00+02:00",
"status": "approved",
…
Yes, Arduino Uno Starter Kit #1 is free tomorrow from 14:00 to 16:00. I have successfully booked it for your robotics project (Booking ID: 30).
```

## Follow-up in the same chat (1.6 s)

```text
Please cancel booking 30, I booked it by mistake.
cancel_booking
{"booking_id": 30}
ok · 39 ms
{
"id": 30,
"equipment_id": 5,
"equipment_name": "Arduino Uno Starter Kit #1",
"student": "Nour Adel",
"start_at": "2026-12-20T12:00:00Z",
"end_at": "2026-12-20T14:00:00Z",
"status": "cancelled",
"overdu…
I have cancelled booking 30 for you.
```

## Server logs for the same calls

MCP server (`docker compose logs mcp`; the caller is a token fingerprint, never the token) and the agent (`docker compose logs app`):

```text
2026-12-19 13:38:23,986 INFO lablend.mcp: tool=search_equipment caller=20c53e86 status=200 duration_ms=27
2026-12-19 13:38:24,482 INFO lablend.mcp: tool=check_availability caller=20c53e86 status=200 duration_ms=31
2026-12-19 13:38:25,161 INFO lablend.mcp: tool=create_booking caller=20c53e86 status=201 duration_ms=31
2026-12-19 13:38:49,978 INFO lablend.mcp: tool=cancel_booking caller=20c53e86 status=200 duration_ms=34

2026-12-19 13:38:23,993 INFO lablend.agent: agent tool=search_equipment user=1 status=ok duration_ms=37
2026-12-19 13:38:24,484 INFO lablend.agent: agent tool=check_availability user=1 status=ok duration_ms=37
2026-12-19 13:38:25,163 INFO lablend.agent: agent tool=create_booking user=1 status=ok duration_ms=36
2026-12-19 13:38:49,980 INFO lablend.agent: agent tool=cancel_booking user=1 status=ok duration_ms=39
```

## Model choice (measured the same day, from inside the app container)

| Model (free tier) | Result for one tool-calling request |
|---|---|
| `gemini-3.5-flash` | read timeout after 60–90 s (twice), one answer after 40 s |
| `gemini-3.8-flash` | HTTP 503 "currently experiencing high demand" |
| `gemini-2.5-flash` | HTTP 404 "no longer available to new users" |
| **`gemini-3.5-flash-lite`** | **HTTP 200 in 0.5–0.8 s, correct tool call** |

A free tier trades predictability for cost: limits and availability can change without notice. The agent code is
provider-neutral (Claude or any OpenAI-compatible API), so switching is one line in the server `.env`.
