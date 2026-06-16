import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { Landing } from './pages/Landing'
import { LoginPage } from './pages/LoginPage'
import { Dashboard } from './pages/Dashboard'
import { UpgradePage } from './pages/UpgradePage'
import { CustomizePage } from './pages/CustomizePage'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/upgrade" element={<UpgradePage />} />
        <Route path="/customize" element={<CustomizePage />} />
      </Routes>
    </BrowserRouter>
  )
}
