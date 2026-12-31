import type { Group } from './consolidate'

export interface Layer {
  id: string
  status: string
  url?: string
  head?: string
  baseVersion?: string
  stackedOn?: string
}
export interface Media {
  file: string
  caption?: string
}
export interface Option {
  label: string
  effect: string
  reversible: boolean
  recommended?: boolean
  image?: string
}
export interface Reply {
  action: string
  text: string
  sent: boolean
}
export interface Activity {
  thread?: string
  parentAlias?: string
  agent: string
  alias?: string
  model?: string
  state?: string
  approvals?: number
  at?: string
  createdAt?: string
  updatedAt?: string
  durationMs?: number
  costUsd?: number
  stale?: boolean
}
export interface Link {
  label?: string
  url: string
}
export interface Attachments {
  media?: Media[]
  layers?: Layer[]
  diff?: string
  explanation?: string
  links?: Link[]
  results?: Link[]
  evidence?: Link[]
}
interface RecordItem extends Attachments {
  id: string
  key: string
  replies?: Reply[]
}
export interface Work extends RecordItem {
  title: string
  description?: string
  repo?: string
  state: string
  blocked?: string
  blockedBy?: string[]
  failing?: boolean
  provisionalOn?: string[]
  active?: boolean
  held?: boolean
  seen?: boolean
  checkedAt?: string
  coveredBy?: string
  stateAt?: string
  activity?: Activity
}
export interface Decision extends RecordItem {
  source?: string
  sourceThread?: string
  question: string
  dueAt?: string
  date?: string
  context?: string[]
  options?: Option[]
  recommendation?: string
  meanwhile?: string
  escalation?: { class: string }
  batchChoice?: number
  blocks?: { id: string; phase: string }[]
}
export type Item = Work | Decision
export interface Project extends Attachments {
  name: string
  title: string
  thread?: string
  logo?: string
  goal?: string
  next?: string
  synced?: number
  work: Work[]
  decisions: Decision[]
  history?: {
    date: string
    question: string
    status: string
    answer: string
    blocks?: Decision['blocks']
    applied?: boolean
    reopen?: string
  }[]
  undelivered?: { action: string; item: string; text: string }[]
}
export interface Entry {
  p: Project
  d: Decision
  id: string
}
export interface Batch {
  p: Project
  items: Group[]
  title: string
  id: string
}
export interface Lists {
  Progress: Project[]
  Inbox: Entry[]
  Review: Batch[]
}
export type Submit = (p: Project, action: string, items: Item[], text?: string) => Promise<void>
