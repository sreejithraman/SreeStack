import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import { App } from './app'
import { Gallery } from './gallery'
import { ImageViewer } from './viewer'
import { connect } from './board'

export { load } from './board'

const container = document.getElementById('root')!
const gallery = container.hasAttribute('data-gallery')
const root = createRoot(container)
flushSync(() => root.render(<ImageViewer>{gallery ? <Gallery /> : <App />}</ImageViewer>))
if (!gallery) connect()
