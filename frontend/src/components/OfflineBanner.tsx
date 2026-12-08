import { useHealth } from '../api/hooks'
import { Button } from './Button'

export function OfflineBanner() {
  const health = useHealth()
  if (!health.isError) return null
  return <div role="status" className="offline-banner flex flex-wrap items-center gap-2 px-4 py-2">
    <span>The local API is unreachable.</span>
    <Button disabled={health.isFetching} onClick={() => void health.refetch()}>
      {health.isFetching ? 'Retrying…' : 'Retry'}
    </Button>
  </div>
}
