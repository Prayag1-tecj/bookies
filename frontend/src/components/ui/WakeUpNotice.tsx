import { useEffect, useState } from 'react'
import { serverAwake } from '@/services/serverWakeUp'
import Spinner from '@/components/ui/Spinner'

const SHOW_AFTER_MS = 3000 // an awake server answers long before this

function WakeUpNotice() {
  const [isWaking, setIsWaking] = useState(false)

  useEffect(() => {
    const timer = window.setTimeout(() => setIsWaking(true), SHOW_AFTER_MS)
    serverAwake.then(() => {
      window.clearTimeout(timer)
      setIsWaking(false)
    })
    return () => window.clearTimeout(timer)
  }, [])

  return (
    <div role="status">
      {isWaking && (
        <div className="mt-4 flex items-center justify-center gap-2 text-sm text-gray-400">
          <Spinner size="sm" />
          <span>Waking up the server. This can take a minute.</span>
        </div>
      )}
    </div>
  )
}

export default WakeUpNotice
