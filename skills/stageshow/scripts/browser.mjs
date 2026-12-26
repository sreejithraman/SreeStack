// The headless browser the filming scripts share. playwright-core is the one
// dependency filming needs and the kit doesn't, so a missing install says how
// to fix it rather than failing on the import. It is Playwright's own Chromium
// (CHROME_PATH overrides): on macOS each launch of the installed Chrome clones
// its app, and the clone stays on disk when Chrome is killed.
let quitting

// End the script early, letting the browser close first: process.exit alone kills it.
export function quit(browser, code) {
  process.exitCode = code
  return (quitting ??= browser.close().catch(() => {}).then(() => process.exit(code)))
}

export async function launch() {
  let chromium
  try {
    ;({ chromium } = await import('playwright-core'))
  } catch {
    console.error('Filming needs playwright-core: run `npm i -D playwright-core` (or pnpm/yarn) in this project, then try again.')
    process.exit(2)
  }
  const path = process.env.CHROME_PATH
  try {
    const browser = await chromium.launch(path ? { executablePath: path } : {})
    process.on('uncaughtException', (error) => {
      if (!quitting) console.error(error)
      quit(browser, 1)
    })
    return browser
  } catch {
    console.error(path ? `Couldn't start the browser at ${path}. Set CHROME_PATH to a Chromium binary, or unset it.` : "Couldn't start Playwright's Chromium: run `npx playwright-core install chromium` in this project, or set CHROME_PATH to a Chromium binary.")
    process.exit(2)
  }
}
