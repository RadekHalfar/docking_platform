# Security

## Threat model
<Who uses the system, what is valuable, who could attack it and how.>

## Untrusted input
<Every place external content enters (uploads, scraped pages, API payloads, LLM output), how it
is parsed (timeouts, memory limits, isolation), and what it can reach.>

## Agent and tool surfaces
<Which capabilities are reachable by an autonomous or external agent (e.g. MCP tools) — read
and query only — and which writes or admin actions live on trusted surfaces only.>

## Credentials
<Where secrets live (environment, secret manager), how they are rotated, what is in .gitignore.>

## Cost and resource ceilings
<Token, compute and rate limits, and the circuit breaker that enforces them.>
