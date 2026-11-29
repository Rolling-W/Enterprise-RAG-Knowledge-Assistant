# Enterprise RAG frontend

React, TypeScript, Vite and SCSS frontend for the enterprise knowledge assistant.

## Run

From this directory:

    npm install
    npm run dev

Open http://localhost:5173. Run npm run check for tests, TypeScript and the
production build. Live API mode is the default. Copy .env.example to .env.local
and set VITE_API_MODE=mock for an independent demo; restart Vite after changes.

## Sprint 4

- Upload with a default Level 1 permission selector.
- Document search, server pagination/sorting/filters, details, permission updates,
  re-indexing and confirmed deletion using backend-provided available_actions.
- Saved conversation history, restore with ordered messages/citations and delete.
- Citation page/line coordinates and unavailable-source states.
- The scoring diagnostics inspector is currently hidden from the assistant page.
- User / Staff / Admin shortcuts with password demo123. For existing demo emails,
  staff@enterprise.local maps to user, manager@enterprise.local to staff and
  executive@enterprise.local to admin.

Routes use HashRouter: /#/login, /#/assistant and /#/documents. Login is in memory.
Saved history is loaded from the backend after signing in. Mock catalog/history
are in memory and reset when the page fully reloads.

On current `main` (`92bfc08`), PR #7 has integrated the Sprint 4 document
catalog, permission, debug, and conversation APIs. Their implementation has
not yet passed the updated cross-layer acceptance plan. Missing APIs show
explicit unavailable states. Unsupported conversation creation switches to
clearly marked search-only mode, using real retrieval in live mode.
Saved messages currently use server retrieval settings because the message
contract accepts content only. Search mode can be toggled within a conversation
and supports keyword, semantic, and hybrid retrieval. Search turns appear in the
open conversation and are discarded when it is reopened from saved history.

The aligned access contract keeps user `clearance_level`, document
`permission_level`, and document `department_id` separate. The backend still
uses `clearance` for the user-side field and assigns uploads to the uploader's
department; this frontend has no department selector. The allowed department
choices remain to be agreed; see [rbac-security.md](../docs/rbac-security.md).

See [Sprint 4 frontend delivery](../docs/frontend-sprint-4.md) for API dependencies,
verification, compatibility details and the handoff checklist. The source of
truth for target endpoints is [api-spec.md](../docs/api-spec.md).

## Independent testing

    npm test
    npm run test:watch
    npm run check

Tests use Vitest and Testing Library with isolated mock transports. They do not
require FastAPI, Qdrant or an LLM, and do not establish server security or durable
storage correctness. The mock supports deterministic offline/server-error/empty
scenarios and simulated indexing. Text uploads support simple fixture matching;
PDF parsing, rendered PDF pages and real ranking are backend integration work.

Google Sans font files are bundled under public/fonts with their OFL license.
