import { AlertCircle, AlertTriangle, CheckCircle, X } from 'lucide-react'
import React, { useEffect } from 'react'

function Toast({ message, type, onClose, duration = 3000 }) {
  useEffect(() => {
    if (duration > 0) {
      const timer = setTimeout(() => {
        onClose()
      }, duration)
      return () => clearTimeout(timer)
    }
  }, [duration, onClose])

  if (!message) return null

  const getBgColor = () => {
    if (type === 'success') return 'bg-green-400'
    if (type === 'warning') return 'bg-yellow-500'
    return 'bg-red-400'
  }

  const getIcon = () => {
    if (type === 'success') return <CheckCircle className="h-5 w-5 text-white" />
    if (type === 'warning') return <AlertTriangle className="h-5 w-5 text-white" />
    return <AlertCircle className="h-5 w-5 text-white" />
  }

  const bgColor = getBgColor()
  const icon = getIcon()

  return (
    <div className="fixed top-4 right-4 z-50 animate-fade-in">
      <style>{`
        @keyframes fade-in {
          from {
            transform: translateX(100%);
            opacity: 0;
          }
          to {
            transform: translateX(0);
            opacity: 1;
          }
        }
        .animate-fade-in {
          animation: fade-in 0.3s ease-out;
        }
      `}</style>
      <div className={`${bgColor} text-white px-6 py-4 rounded-lg shadow-lg flex items-center gap-3 min-w-[300px] max-w-[500px]`}>
        {icon}
        <p className="flex-1 text-sm font-medium">{message}</p>
        <button
          onClick={onClose}
          className="text-white hover:text-gray-200 transition-colors"
          aria-label="Close"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  )
}

export default Toast

