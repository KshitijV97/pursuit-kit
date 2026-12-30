# Public signup with Google

## Connect from an AI client

Ask the operator for the **Connect Pursuit Kit** link at `https://YOUR-HOST/connect`. It shows the exact server URL and setup instructions. Anyone with a verified Google account can create a free workspace on this deployment. No invitation, local Pursuit Kit installation, payment or Pursuit Kit authenticator is required. Google can still challenge the sign-in.

Use **one** of these options. For commands, replace `YOUR-HOST` with the actual hostname. Keep the exact `/mcp` path without a trailing slash.

| Client | One-time setup |
| --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | Open Settings → MCP servers. Add a Streamable HTTP server called pursuit-kit with the server URL. Save and select Authenticate. |
| [Antigravity](https://antigravity.google/docs/mcp/) | Open Plugins → Installed → MCP Servers in the Software Engineering layout. Add the custom server using Automatic OAuth and authenticate. |
| [OpenCode](https://opencode.ai/docs/mcp-servers/) | Run `opencode mcp add --global pursuit-kit --url https://YOUR-HOST/mcp` and `opencode mcp auth pursuit-kit`. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Run `claude mcp add --scope user --transport http pursuit-kit https://YOUR-HOST/mcp`. Open `/mcp`, choose pursuit-kit and authenticate. |

1. Use the browser on the same computer for desktop authorization. Choose **Continue with Google**. Your first sign-in creates your workspace.
2. Check the site, client and return address. A local callback identifies a compatible client by its address, not a verified publisher. Only approve connections you started. Enter the name for your resume and optionally your contact line.
3. To import a resume in chat, check the career access box. This permission allows **all your connected apps** to read notes and source excerpts, replace imports and save decisions. Leave it off to enter notes on the website and share only matched evidence and resume access. Change the setting in **Career profile**.
4. Select **Allow**. Return to chat and ask “Open my Pursuit Kit workspace and show which client is connected.” If a connection expires, restart authorization. Use the same Google account across clients.
5. Attach your resume or paste the text. Ask “Use Pursuit Kit to compare and import my resume one role at a time. Ask me before resolving differences or replacing a source.” Confirm the facts you want to use.
6. Paste a public job link and ask “Read this posting and use Pursuit Kit to draft a resume from my confirmed evidence. Show me the saved draft, citations and any unsupported claims.” The AI client reads the page and passes the job text to Pursuit Kit. If the posting requires login or cannot be read, paste the duties and qualifications. Review, edit and approve the exact revision before requesting PDF and Word links.

The chat provider handles the AI work. Anyone holding a temporary download link can retrieve its file until the link expires or the grant is revoked. To disconnect, open the workspace and use **Connected apps**. Signing out of the website leaves authorized clients connected.

## Connect from a website

Use the same HTTPS server URL and OAuth. Web clients may restrict custom connections by plan, location or organization policy. A successful connection in a coding client does not automatically authorize the website.

- **[Claude.ai](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)** — In Connectors, choose **+ Add → Add custom connector**, enter Pursuit Kit and the URL, then connect. Free accounts can add one custom connector. Organization owners may need to enable it first.
- **[Gemini](https://support.google.com/gemini/answer/17209137?hl=en)** — Open Connected Apps → Custom apps → Add a custom app in the web app. Paste the URL and connect. Select it with `@` in chat. Google currently requires a US personal account, age 18+, English and history on. The operator must enable the exact Gemini callback.
- **[ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)** — In Plugins → **+ → Add custom MCP server**, enter the name and URL, choose OAuth with automatic registration and review the tools. In the older interface use Apps → Create. Full custom MCP access depends on Business or Enterprise/Edu workspace permissions. A workspace admin may need to set this up and publish it internally.

## Deploy the open service

This is a distinct deployment mode. Use a fresh Supabase project, database, cookie key and hostname to keep private and paid accounts, grants and signup policies separate. The existing owner-only database trigger rejects new users. Leave it in place on the original service.

1. Create the Supabase project. Use the [session pooler and private schema](run-hosted-pilot.md#session-pooler-tls) with a dedicated database role, and an ES256 or RS256 signing key. Keep the private schema out of the Data API. Do not run `private-signup.sql`.
2. Configure [Supabase Google sign-in](https://supabase.com/docs/guides/auth/social-sign-in/auth-google). In Google Cloud, create a web OAuth client, enable external access and set the redirect URI to the Supabase callback shown for the project, usually `https://PROJECT.supabase.co/auth/v1/callback`. Set the Google client ID and secret **in Supabase**. Enable new signups and Google only. Disable email/password, anonymous sign-in, other providers and manual identity linking. [Google exempts basic sign-in from its test-user restriction](https://support.google.com/cloud/answer/15549945?hl=en). Set the branding homepage to your HTTPS origin and link its `/privacy` page. Complete Google's production publishing requirements for open signup.
3. Deploy [render-public.yaml](../render-public.yaml) as a separate Blueprint. Supply `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. The Blueprint sets `PURSUIT_PUBLIC_GOOGLE=true` and [generates a fresh cookie key](https://render.com/docs/blueprint-spec#setting-environment-variables). For manual deployments set the flag yourself and use `cryptography.fernet.Fernet.generate_key()` for `HOSTED_COOKIE_KEY`. Leave owner and Stripe settings empty and recovery disabled. Keep secrets in service settings. The default origin is Render's HTTPS origin. Set `PUBLIC_URL` for a custom domain, with no trailing slash.
4. Set the Supabase Site URL to the canonical origin. Allow the exact redirect `https://YOUR-HOST/auth/google/callback`. The server uses PKCE, verifies the Supabase JWT and checks the Google identity, verified email and user ID before creating a workspace. The Google provider callback and each MCP client callback serve different purposes.
5. Check [ChatGPT's production return address](https://developers.openai.com/plugins/build/auth) in server management. Set `CHATGPT_REDIRECT_URI` to that exact URL when different from the default. For [Gemini](https://developers.google.com/connected-apps/mcp/oauth), set `GEMINI_REDIRECT_URI` to the exact production address assigned by Google. One configured URI per web client is supported. Leave Gemini disabled if the address is unknown. Claude.ai and [both Antigravity callbacks](https://antigravity.google/docs/build-mcp-servers/) are included. Desktop clients may select an unprivileged loopback port at registration. Each authorization is bound to the registered URI.
6. Before public rollout, configure rate limits and request size limits at the hosting edge for login, registration and MCP traffic. Keep tokens, authorization codes, download paths and career data out of logs. Set `PUBLIC_SUPPORT_EMAIL` to your public support address. Check the published `/privacy` page against your deployment and establish a process for deletion requests.
7. Verify `/connect`, `/.well-known/oauth-protected-resource`, `/.well-known/oauth-authorization-server` and a 401 for anonymous MCP requests. With two independent Google accounts, test first sign-in, denial, profile import, approval, export and disconnect. Confirm one account cannot read the other's drafts. Repeat connection and refresh with each real client before announcing support. Run `.venv/bin/python -m unittest discover -s tests/hosted` for synthetic coverage.

To pause new registrations disable new signups in Supabase. To take the service offline, suspend this deployment. Keep the original private deployment and database unchanged. Existing grants remain stored until revoked or expired.

## Optional plugins

The public server generates ZIP packages at `/plugins/codex.zip`, `/plugins/claude-code.zip` and `/plugins/antigravity.zip`. The URL in each package comes from the deployment origin. No local server, API key or executable is bundled. Publishing in a directory requires a separate submission. Use direct MCP setup if you don't want to install a plugin.

- [Codex](https://developers.openai.com/plugins/build/plugins) uses the portable plugin manifest and remote MCP configuration. Extract into a plugin folder and add that folder to your marketplace, or submit through the OpenAI plugin process.
- [Claude Code](https://code.claude.com/docs/en/plugins-reference) uses a Claude plugin manifest and `.mcp.json`. Extract and run `claude plugin validate --strict ./pursuit-kit`, then test with `claude --plugin-dir ./pursuit-kit`. Add an icon and a deployment-specific privacy policy before seeking a directory listing.
- [Antigravity](https://antigravity.google/docs/build-plugins/) uses `plugin.json` and `mcp_config.json`. Extract and run `agy plugin validate --strict ./pursuit-kit` before local installation or distribution.
