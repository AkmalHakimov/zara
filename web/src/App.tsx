import React from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import Layout from './components/Layout'
import Chat from './pages/Chat'
import Graph from './pages/Graph'
import Memories from './pages/Memories'
import Profile from './pages/Profile'
import Tools from './pages/Tools'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Graph runs full-screen — no sidebar (used as Telegram Mini App) */}
        <Route path="/graph" element={<Graph />} />

        {/* All other pages use the sidebar layout */}
        <Route path="*" element={
          <Layout>
            <Routes>
              <Route path="/"         element={<Chat />} />
              <Route path="/memories" element={<Memories />} />
              <Route path="/profile"  element={<Profile />} />
              <Route path="/tools"    element={<Tools />} />
            </Routes>
          </Layout>
        } />
      </Routes>
    </BrowserRouter>
  )
}
