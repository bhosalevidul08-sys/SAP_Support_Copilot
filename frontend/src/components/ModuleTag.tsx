import type { CSSProperties } from 'react'

const colors: Record<string, string> = {
  ABAP: '#288767', BW: '#3b728b', Basis: '#68678f', CS: '#986338',
  FICO: '#11776e', HCM: '#a24d5c', IDM: '#766596', MM: '#667a37',
  PLM: '#916b2e', PP: '#a15736', PS: '#526e9f', QM: '#3a7c7b',
  SD: '#96657f', UAM: '#715681', WM: '#678246',
}

export function ModuleTag({ module }: { module: string }) {
  return <span className="module-tag" style={{ '--module-color': colors[module] ?? 'var(--accent)' } as CSSProperties}>
    {module}
  </span>
}
