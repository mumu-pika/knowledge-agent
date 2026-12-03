# Desktop client

The Tauri 2 client shares UI and API types with the web client. It uses the Tauri HTTP plugin and an allowlist for the enterprise API origin. The bearer token exists only in JavaScript memory and is cleared on logout or window close. Users log in again after restarting.

For development, the default `VITE_API_URL` is `http://localhost:8000`. From the repository root, run `cd frontend` and then `pnpm --filter @knowledge-agent/desktop tauri dev` in either PowerShell or CMD. For an internal build, set `VITE_API_URL` to the deployed HTTPS API, edit `apps/desktop/src-tauri/capabilities/default.json` to allow exactly that origin, then run `pnpm --filter @knowledge-agent/desktop tauri build`. The URL scope also checks redirect destinations. Package signing and managed distribution should follow the enterprise release process; automatic updates are outside this phase.

To set the build-time API URL in PowerShell:

```powershell
$env:VITE_API_URL = "https://api.example.internal"
```

In CMD:

```bat
set "VITE_API_URL=https://api.example.internal"
```

Build prerequisites: Rust 1.90 or newer, Windows C++ build tools, WebView2, Node 24, pnpm 10. The frontend Vite build can be verified independently with `pnpm --filter @knowledge-agent/desktop build`.
