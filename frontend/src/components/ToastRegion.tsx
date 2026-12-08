import { useEffect, useState } from 'react'

const eventName = 'ssc:toast'

export function toast(message: string, error = false) {
  window.dispatchEvent(new CustomEvent(eventName, { detail: { message, error } }))
}

export function ToastRegion() {
  const [notice, setNotice] = useState<{ message: string; error: boolean } | null>(null)
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const show = (event: Event) => {
      clearTimeout(timer)
      setNotice((event as CustomEvent<{ message: string; error: boolean }>).detail)
      timer = setTimeout(() => setNotice(null), 4500)
    }
    window.addEventListener(eventName, show)
    return () => { window.removeEventListener(eventName, show); clearTimeout(timer) }
  }, [])
  return <div role="status" className="toast-region">
    {notice && <div className="toast" data-error={notice.error}>{notice.message}</div>}
  </div>
}
