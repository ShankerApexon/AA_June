import React from 'react'

function Header() {
  return (
    <div className="bg-gradient-to-r from-purple-300 via-purple-200 to-pink-300 px-6 py-6 shadow-lg relative">
      {/* Apexon Logo and Name - Left corner */}
      <div className="absolute left-6 top-6 flex items-center gap-3">
        <img 
          src="/apexon_logo.svg" 
          alt="Apexon" 
          className="h-10 w-10"
        />
        <span className="text-2xl font-semibold text-purple-900 tracking-tight drop-shadow-lg">
          Apexon
        </span>
      </div>
      
      {/* Main header - AssureAlpha */}
      <div className="flex justify-center">
        <h1 className="text-5xl font-extrabold text-purple-900 tracking-tight drop-shadow-lg">
          AssureAlpha
        </h1>
      </div>
      
      {/* Sub-header - Bottom right aligned */}
      <div className="absolute bottom-3 right-6">
        <p className="text-lg italic font-cursive text-purple-800 font-semibold">
          Accelerate your Quality engineering journey...
        </p>
      </div>
    </div>
  )
}

export default Header

