import { Field } from '../components/Field'
import { EmptyState } from '../components/EmptyState'

/**
 * A destination whose screen is built in a later step. It says so plainly
 * rather than showing an empty chrome that looks broken.
 */
export default function Pending({ title, what }: { title: string; what: string }) {
  return (
    <div className="pre-printed h-full overflow-y-auto px-[16px] py-[13px]">
      <Field label={title} className="max-w-[860px]">
        <EmptyState title={`${title} is built in the next step`}>{what}</EmptyState>
      </Field>
    </div>
  )
}
