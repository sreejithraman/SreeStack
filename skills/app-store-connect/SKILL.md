---
name: app-store-connect
description: Use when asked to check App Store Connect builds, investigate TestFlight crashes or feedback, distribute betas, install ad hoc builds on an iPhone over Tailscale, prepare or submit a release, fix App Review blockers, update store listings, inspect or change pricing and schedules, manage in-app events, store assets, or Apple Ads, or run asc commands. Also use for signing, export, or notarization as part of app distribution. Excludes local Simulator debugging.
---

# App Store Connect usage

Run or design `asc` commands—or prepare store-listing copy and workflow drafts—for App
Store Connect builds, TestFlight, releases, metadata, pricing, signing, notarization, or
Apple Ads. Start from the requested App Store Connect task, and leave the requested draft,
inspection output, verified `asc` command plan, or authorized mutation receipts. You are
done when the matching workflow guide's requested handoff is complete—with installed-CLI
checks, exit status, and partial receipts verified whenever `asc` commands ran—or the exact
blocker is reported.

Read only the workflow guide needed for the request; follow its supporting links when their
stated condition applies. Switching guides keeps the current task, resolved IDs, and
authorization. Read app IDs, auth profiles, build selection, and release rules from the
current project, and reuse its release scripts where they cover the task. These guides
provide procedures, not permission for unrelated account changes or test mutations.

## Command discovery

CLI reference: [App-Store-Connect-CLI](https://github.com/rorkai/App-Store-Connect-CLI).

- Check `asc version` and use the installed command’s `--help` to verify examples before running them. The guides may cover a newer CLI version.
  - `asc --help`
  - `asc builds --help`
  - `asc builds list --help`
- Use `asc search` for local, deterministic command discovery when you know the workflow but not the command path.
  - `asc search "submit app for review"`
  - `asc search --output table "upload build"`
- Use `asc schema` to inspect bundled App Store Connect endpoint schemas and request/query fields before designing API-facing commands.
  - `asc schema --pretty "GET /v1/apps"`
  - `asc schema --method POST appStoreVersions`
- Use `asc capabilities` to explain CLI-supported, partial, web-session, and public-API-limited workflow coverage.
  - `asc capabilities --area release --output table`
  - `asc capabilities --status web-session --output table`
  - `asc capabilities --status not-public-api --output markdown`

### Native commands and related records

Use native commands for reads and writes; find them with `asc search "TASK"` or `--help`. Use `asc api <METHOD> <PATH>` only when no native command covers the task; its writes require `--confirm`. Keep authentication inside the CLI rather than constructing `curl` requests with `asc auth token`.

Where a native read supports `--include`, fetch related records in one call and inspect the JSON `included` array:

- `asc versions view --version-id "VERSION_ID" --include build,appStoreVersionSubmission --output json`
- `asc builds info --build-id "BUILD_ID" --include buildBetaDetail,betaAppReviewSubmission,betaGroups --output json`
- `asc iap view --id "IAP_ID" --include inAppPurchaseLocalizations,appStoreReviewScreenshot --output json`
- `asc review submissions-get --id "SUBMISSION_ID" --include items,appStoreVersionForReview --output json`

Native single-resource and child-list reads include `asc localizations view`, `asc testflight groups builds list`, and `asc pricing availability territory-availabilities`; check their leaf help for selectors.

## Canonical verbs (current asc)

- Prefer `view` over legacy `get` aliases for read-only commands in docs and automation.
  - `asc apps view --id "APP_ID"`
  - `asc versions view --version-id "VERSION_ID" --include build`
  - Without `--include`, `asc versions view` returns a deprecated summary. Prefer `--include build` and `--include appStoreVersionSubmission` over the legacy `--include-build` and `--include-submission` flags.
  - `asc pricing availability view --app "APP_ID"`
- Prefer `edit` for update-only availability surfaces and other canonical edit flows.
  - `asc pricing availability edit --app "APP_ID" --territory "USA,GBR" --available true`
  - `asc app-setup availability edit --app "APP_ID" --territory "USA,GBR" --available true`
  - `asc xcode version edit --build-number "42"`
- Use `asc pricing availability create` to initialize app availability before using the update-only `edit` command. If Apple rejects the public-API bootstrap, authenticate a web session and use `asc web apps availability create`, or configure Pricing and Availability in App Store Connect.
  - `asc pricing availability create --app "APP_ID" --territory "USA,GBR" --available true --available-in-new-territories true`
  - `asc web apps availability create --app "APP_ID" --territory "USA,GBR" --available-in-new-territories true`
- Keep `set` where the CLI intentionally models a higher-level replacement/configuration flow and `--help` still shows `set` as the canonical verb.

## Flag conventions

- Use explicit long flags (e.g., `--app`, `--output`).
- Prefer explicit flags in automation; some newer commands can prompt for missing fields when run interactively.
- Destructive operations require `--confirm`.
- Use `--paginate` when the user wants all pages.
- Put command-specific flags after the leaf subcommand; parent groups reject misplaced flags.
- Treat `--next` URLs as opaque continuations. Keep new filters, sorting, and page-size flags off continuation requests; follow leaf help for required selectors.

## Output formats

- Output defaults are TTY-aware: `table` in interactive terminals, `json` when piped or non-interactive.
- Use `--output table` or `--output markdown` only for human-readable output.
- `--pretty` is only valid with JSON output.
- Check the exit status as well as stdout. Failed batches can emit partial receipts; inspect completed actions and resource IDs before retrying mutations.

## Authentication and defaults

- Use the existing `asc` profile, whether in the Keychain or the config file (`asc auth status` shows it); run `asc auth login` only when no working profile exists.
- Fallback env vars: `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_PRIVATE_KEY_PATH`, `ASC_PRIVATE_KEY`, `ASC_PRIVATE_KEY_B64`.
- `ASC_APP_ID` can provide a default app ID.
- App Store Server API reads live under `asc storekit` and use separate In-App Purchase keys registered with `asc storekit auth login`, rather than `asc auth` profiles.
- When permissions are unclear, inspect exact API key role coverage with `asc web auth capabilities`.
  - This lives under the web-session auth surface.
  - It can resolve the current local auth by default, or inspect a specific key with `--key-id`.
- When API key setup is requested, create an App Store Connect team API key through a cached Apple Account web session with `asc web api-keys create`.
  - An Account Holder or Admin session is required; use `asc web auth login --apple-id "user@example.com"` first when needed.
  - The command saves the one-time P8 as `AuthKey_<KEY_ID>.p8` without printing its contents; choose an explicit private directory with `--output-dir`.
  - Example: `asc web api-keys create --name "CI uploads" --role APP_MANAGER --output-dir "./keys" --output json`.

### Reuse authentication before requesting another code

- API-key authentication (`asc auth`) and Apple Account web sessions (`asc web auth`) are separate. Inspect `asc auth status` and command capabilities before starting a web login. An API profile name is a local label, not an app-level permission boundary.
- For web-only work, check `asc web auth status --apple-id "user@example.com" --output json` first. Reuse an authenticated cached session and verify its provider matches the intended account before mutations. Preserve trust and session state during routine preparation.
- Give one process ownership of interactive sign-in for an Apple Account. While a code prompt is pending, continue that same process; serialize other sign-ins for that account so another login does not invalidate its challenge.
- Match a code to the current prompt. A trusted-device notification and SMS fallback are separate verification steps. Once the CLI announces phone delivery, use the newly delivered phone code. Inspect the installed command's help for supported resend or recovery; deliberate bad-code submission is not a resend strategy.
- On failure, distinguish code rejection from a timeout after verification or provider selection. Inspect the exact error and installed version before requesting more codes. Increasing a request timeout does not verify that an interactive-session problem is fixed.
- After login, verify `authenticated` and the selected provider with a separate status read. Confirm the next web operation reuses the cache before reporting success. Sessions can expire later; report the verified current state.
- Inspect `asc web auth login --help` before configuring a supported `--two-factor-code-command`. Keep credentials and codes out of logs, source, shell history, and PRs. Use only authentication mechanisms supported by the installed CLI; a password-manager passkey or browser sign-in does not establish CLI cache authentication.
- A fresh non-interactive web sign-in requires `--two-factor-code-command` or `ASC_WEB_2FA_CODE_COMMAND`; cached-session reuse does not require a fresh sign-in.
- Select a public team ID with `--public-provider-id`; `--provider-id` takes Apple's numeric provider ID. API profile names are separate local labels.

## Timeouts

- `ASC_TIMEOUT` / `ASC_TIMEOUT_SECONDS` control request timeouts.
- `ASC_UPLOAD_TIMEOUT` / `ASC_UPLOAD_TIMEOUT_SECONDS` control upload timeouts.

## Workflow guides

| Task | Read |
| --- | --- |
| Resolve app, version, build, or group IDs | [asc-id-resolver](references/asc-id-resolver/guide.md) |
| Inspect builds, processing, or retention | [asc-build-lifecycle](references/asc-build-lifecycle/guide.md) |
| Distribute TestFlight builds and manage testers | [asc-testflight-orchestration](references/asc-testflight-orchestration/guide.md) |
| Read TestFlight crashes and feedback | [asc-crash-triage](references/asc-crash-triage/guide.md) |
| Archive or export with Xcode | [asc-xcode-build](references/asc-xcode-build/guide.md) |
| Compile or package a prepared iOS xtool project on Linux | [Portable iOS builds](references/asc-xcode-build/references/portable-ios.md) |
| Set up certificates, profiles, and signing | [asc-signing-setup](references/asc-signing-setup/guide.md) |
| Diagnose review blockers, rejection, or stuck submissions | [asc-submission-health](references/asc-submission-health/guide.md) |
| Stage, publish, or submit a release | [asc-release-flow](references/asc-release-flow/guide.md) |
| Sync store metadata, App Clip headers, or preview assets | [asc-metadata-sync](references/asc-metadata-sync/guide.md) |
| Upload reusable Asset Library media or assign localized placements | [Asset Library](references/asc-metadata-sync/references/asset-library.md) |
| Create, localize, or submit in-app events | [In-app events](references/asc-in-app-events/guide.md) |
| Translate store metadata | [asc-localize-metadata](references/asc-localize-metadata/guide.md) |
| Write What’s New release notes | [asc-whats-new-writer](references/asc-whats-new-writer/guide.md) |
| Capture, frame, and upload screenshots | [asc-shots-pipeline](references/asc-shots-pipeline/guide.md) |
| Resize existing screenshots | [asc-screenshot-resize](references/asc-screenshot-resize/guide.md) |
| Audit App Store search optimization | [asc-aso-audit](references/asc-aso-audit/guide.md) |
| Fetch analytics reports | [asc-analytics-reports](references/asc-analytics-reports/guide.md) |
| Localize subscriptions and in-app purchases | [asc-subscription-localization](references/asc-subscription-localization/guide.md) |
| Inspect subscription/IAP prices and schedules, or set PPP prices | [asc-ppp-pricing](references/asc-ppp-pricing/guide.md) |
| Sync a RevenueCat product catalog | [asc-revenuecat-catalog-sync](references/asc-revenuecat-catalog-sync/guide.md) |
| Distribute ad hoc builds via S3 or install on an iPhone away from home over Tailscale | [asc-ad-hoc-distribution](references/asc-ad-hoc-distribution/guide.md) |
| Notarize macOS apps | [asc-notarization](references/asc-notarization/guide.md) |
| Create an app record through the browser | [asc-app-create-ui](references/asc-app-create-ui/guide.md) |
| Define repeatable asc workflows | [asc-workflow](references/asc-workflow/guide.md) |
| Manage Apple Ads auth, campaigns, or reports | [asc-apple-ads](references/asc-apple-ads/guide.md) |
| Submit an app to the CLI project’s showcase | [asc-wall-submit](references/asc-wall-submit/guide.md) |
