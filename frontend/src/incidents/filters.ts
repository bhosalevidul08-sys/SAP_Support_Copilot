/** The four filters the incident list endpoint accepts, plus the search box. */
export type Filters = {
  q: string
  module: string
  support_team: string
  source: string
  split: string
}

export const EMPTY_FILTERS: Filters = {
  q: '', module: '', support_team: '', source: '', split: '',
}
