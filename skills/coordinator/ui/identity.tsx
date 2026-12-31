import { useId, useState } from 'react'
import claude from '@lobehub/icons-static-svg/icons/claude-color.svg'
import codex from '@lobehub/icons-static-svg/icons/codex-color.svg'
import gemini from '@lobehub/icons-static-svg/icons/gemini-color.svg'
import { Icon } from './shared'
import type { Project } from './types'

const marks = { claude, codex, gemini }
export function ModelIcon({ model }: { model?: string }) {
  const id = useId()
  const family = model?.match(/(?:^|[/:.\s_-])(claude|codex|gpt|gemini)(?=$|[\d.\s_:/-])/i)?.[1].toLowerCase()
  if (!family) return null
  const key = family === 'gpt' ? 'codex' : (family as keyof typeof marks)
  // Only the bundled SVG enters the markup. Each gradient needs a distinct id.
  const svg = marks[key].replaceAll('_R_0_', id).replace(/ style="[^"]*"/g, '')
  return (
    <span
      className="model-icon"
      aria-hidden="true"
      data-model={key}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  )
}

export function ProjectIcon({ project }: { project: Project }) {
  const [broken, setBroken] = useState<string>()
  const { title, name, logo } = project
  const words = (title || name).match(/[\p{L}\p{N}]+/gu) || []
  const initials =
    words
      .slice(0, 2)
      .map((word) => Array.from(word)[0])
      .join('')
      .toUpperCase() || '?'
  const tone = Array.from(name).reduce((sum, c) => (sum * 31 + c.codePointAt(0)!) % 6, 0)
  return (
    <span aria-hidden="true" className={'project-icon tone-' + tone} data-initials={initials}>
      {logo && /^[a-f0-9]{16}\.(png|webp)$/.test(logo) && (
        <img hidden={broken === logo} alt="" src={'/media/' + logo} onError={() => setBroken(logo)} />
      )}
    </span>
  )
}

export function threadLink(source?: string) {
  const match = source?.match(
    /(?:^|[\s(<])(t3-thread:\/\/v2|https:\/\/app\.t3\.codes\/threads)\/([\w.-]+)\/([\w.:%-]+(?:\/[\w.:%-]+)*)(?=$|[?#\s)>])/i
  )
  if (!match) return
  const [, scheme, environment, thread] = match
  if (!scheme || !environment || !thread || (/^https/i.test(scheme) && thread.includes('/'))) return
  if ([environment, thread].some((part) => /^(?:\.|%2e){1,2}$/i.test(part))) return
  const id = thread.replaceAll(':', '%3A').replaceAll('/', '%2F')
  return `https://app.t3.codes/threads/${environment}/${id}`
}

export function ThreadLink({
  source,
  label = 'Open in T3',
  symbol = 'link',
}: {
  source?: string
  label?: string
  symbol?: string
}) {
  const href = threadLink(source)
  return href ? (
    <a className="thread-link" href={href} rel="noreferrer" aria-label={label}>
      <Icon name={symbol} />
      <span>{label}</span>
    </a>
  ) : null
}
