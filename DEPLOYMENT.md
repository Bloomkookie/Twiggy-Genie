# Deploy Twiggy Genie to Render

The repository has a Dockerfile and render.yaml Blueprint with a persistent disk
mounted at /data (SQLite database /data/twiggy.sqlite). The paid starter
instance and persistent disk can incur charges; check Render's dashboard pricing
and approve the service only if you accept it. Do not use a free ephemeral disk.
Automatic Render external URL discovery sets the server's trusted public host;
the internal MCP URL uses PORT (Render injects it) over loopback.

## 1. Public GitHub repository

Create a new empty PUBLIC repository named twiggy-genie from your own GitHub
account after the competition unlock date. Do not initialize with a README.
The code archive already contains a README and ARCHITECTURE.md. Check the
competition's dataset redistribution rules before publishing data. If the
dataset may be included, push the contained data JSON files; otherwise follow
the authorized dataset handling instructions from the competition and do not
publish the ZIP/data without permission.

The release archive also includes a Git history bundle. To preserve all genuine development commits instead of creating a fresh single commit, use:

```bash
cd ~/Downloads
git clone twiggy-genie-history.bundle twiggy-genie-repo
cd twiggy-genie-repo
git remote set-url origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```

Alternatively, on macOS after extracting the plain source folder:

```bash
cd ~/Downloads/twiggy-genie
git init -b main
git add .
git commit -m "Twiggy Genie Round 2 project"
git remote add origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```

Use GitHub's normal sign-in mechanism. Keep .env, keys, and sqlite files out of
Git. The repository must be public for the evaluator.

## 2. Deploy

1. Sign in at https://dashboard.render.com/.
2. Select New > Blueprint and select the public GitHub repository.
3. Render reads render.yaml; verify the service plan, /data mount and costs before approving.
4. Enter LLM_API_KEY as a private environment secret. Never paste the key into
   a public repo, chat, frontend file or screenshot.
5. The default model is gemini-3.5-flash-lite, via the Gemini OpenAI-compatible
   endpoint. If your AI Studio access differs, set LLM_MODEL to a compatible
   model available to your account. LLM_INPUT_USD_PER_MILLION and
   LLM_OUTPUT_USD_PER_MILLION are configurable paid-tier estimates for token
   accounting, not guaranteed billing charges.
6. Wait for the service to deploy. Copy the actual public URL from Render.
7. Verify /health returns 120 restaurants and 3000 dishes. Verify /docs, /mcp
   using a bearer token, and the web UI.

Official references (verified 23 December 2026):
- https://render.com/docs/disks
- https://render.com/docs/blueprint-spec
- https://render.com/docs/environment-variables
- https://render.com/docs/configure-environment-variables
- https://ai.google.dev/gemini-api/docs/openai
- https://ai.google.dev/gemini-api/docs/models
- https://ai.google.dev/gemini-api/docs/pricing

## 3. Public smoke/eval

```bash
curl https://YOUR_RENDER_HOST/health
curl -X POST https://YOUR_RENDER_HOST/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
python evals/run_evals.py --base-url https://YOUR_RENDER_HOST --out evals/render-results.json
```

Use MCP Inspector from your laptop (npx @modelcontextprotocol/inspector),
Streamable HTTP, public URL /mcp, Authorization: Bearer <token>.
Test add, preview and place, stale/replayed confirmation, and wrong-user
access. To ensure the live evaluation really uses Gemini, check llm_tokens and
mode in evals/render-results.json; a fallback is not a successful live-LLM
benchmark. Commit only the results report, not secrets or tokens.

## 4. Submission checklist

- Public GitHub repository created after brief unlocks.
- Public web UI and /mcp endpoint reachable without your local computer.
- Persistent disk verified after redeploy.
- Redeploy, verify signup/log in, search, chat, cart, "yes" confirmation, SSE.
- Test 2 different accounts; no cross-user cart/order access.
- Enable Gemini key only in server environment. Confirm model usage.
- Test group invites with two browser profiles, voice input/output in a supported
  browser and time-of-day recommendations.
- Record actual results and one failed eval/fix in README.
- Submit links only once the live site is verified.

The source is prepared, but repository creation, Render billing/approval,
secret entry and public URL verification require the project owner's accounts;
none are represented as completed in this local build.
