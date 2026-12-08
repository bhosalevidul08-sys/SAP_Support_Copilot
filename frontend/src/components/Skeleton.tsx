/**
 * A box awaiting its impression. Deliberately still: a repeat user watching
 * this a hundred times a day pays for every shimmer, and the stream's own
 * progress indicator already says work is happening.
 */
export function Skeleton({ w = '100%', h = 13, className = '' }: {
  w?: number | string
  h?: number
  className?: string
}) {
  return (
    <span
      aria-hidden="true"
      className={`skeleton-line block bg-rule ${className}`}
      style={{ width: typeof w === 'number' ? `${w}px` : w, height: `${h}px` }}
    />
  )
}

/** A stack of lines standing in for a paragraph or a run of rows. */
export function SkeletonLines({ lines = 3, widths }: { lines?: number; widths?: string[] }) {
  const fallback = ['92%', '78%', '85%', '64%', '71%', '80%']
  return (
    <span className="flex flex-col gap-[7px] py-[3px]">
      {Array.from({ length: lines }, (_, index) => (
        <Skeleton key={index} w={(widths ?? fallback)[index % (widths ?? fallback).length]} />
      ))}
    </span>
  )
}
