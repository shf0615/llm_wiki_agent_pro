import { useState, useCallback, useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { AppRoutes } from './router'
import { ToastContainer, subscribeToasts, removeToast, type ToastItem } from '@/components/Toast'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { SearchBox } from '@/components/SearchBox/SearchBox'
import { useWikiStore } from '@/stores/wikiStore'
import { useChatStore } from '@/stores/chatStore'
import { ChatPanelPage } from '@/pages/ChatPanel'
import './App.css'

function App() {
  const location = useLocation()
  const { currentWiki } = useWikiStore()
  const { currentWikiId, setCurrentWikiId } = useChatStore()
  const [toasts, setToasts] = useState<ToastItem[]>([])

  // Sync wiki selection from wikiStore to chatStore
  useEffect(() => {
    if (currentWiki && currentWiki.id !== currentWikiId) {
      setCurrentWikiId(currentWiki.id)
    }
    if (!currentWiki && currentWikiId) {
      setCurrentWikiId(null)
    }
  }, [currentWiki, currentWikiId, setCurrentWikiId])

  useEffect(() => {
    const unsubscribe = subscribeToasts(setToasts)
    return () => unsubscribe()
  }, [])

  const handleRemoveToast = useCallback((id: string) => {
    removeToast(id)
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const navItems = [
    { path: '/', label: 'Wikis' },
    { path: '/pending', label: 'Pending' },
    { path: '/costs', label: 'Costs' },
    { path: '/chat', label: 'Chat' },
  ]

  return (
    <ErrorBoundary>
      <div className="app">
        <ToastContainer toasts={toasts} onRemove={handleRemoveToast} />

        {/* Top Navigation Bar */}
        <header className="app-header">
          <div className="app-header-inner">
            <Link to="/" className="app-logo">
              <h1>LLM Wiki</h1>
            </Link>
            <nav className="app-nav">
              {navItems.map((item) => (
                <Link
                  key={item.path}
                  to={item.path}
                  className={`app-nav-link ${location.pathname === item.path ? 'active' : ''}`}
                >
                  {item.label}
                </Link>
              ))}
            </nav>
            {currentWiki && (
              <div className="app-wiki-badge">
                <span className="app-wiki-label">Current Wiki</span>
                <span className="app-wiki-name">{currentWiki.name}</span>
              </div>
            )}
            <SearchBox wikiId={currentWiki?.id} />
          </div>
        </header>

        {/* Main Content Area */}
        <div className="app-body">
          <main className="app-main">
            <AppRoutes />
          </main>
          {/* Global Chat Panel - visible on all pages except /chat */}
          {location.pathname !== '/chat' && (
            <aside className="app-chat-sidebar">
              <div className="app-chat-sidebar-inner">
                <ChatPanelPage />
              </div>
            </aside>
          )}
        </div>
      </div>
    </ErrorBoundary>
  )
}

export default App
