import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

/**
 * 苹果玻璃导航。
 * - 顶部停在 night hero 上:暗玻璃 + 白字(融入沉浸幕)
 * - 滚动后 / 亮底页(onLight):浅玻璃 + 深字 + 发丝线
 */
export function Header({ email, onLight }: { email?: string; onLight?: boolean }) {
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 60)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])

  const dark = !scrolled && !onLight

  return (
    <header
      className="sticky top-0 z-50 h-[52px] border-b transition-colors duration-300"
      style={{
        background: dark ? 'rgba(11,26,23,.55)' : 'rgba(245,245,247,.8)',
        borderColor: dark ? 'rgba(255,255,255,.12)' : 'var(--color-line)',
        backdropFilter: 'saturate(180%) blur(20px)',
        WebkitBackdropFilter: 'saturate(180%) blur(20px)',
      }}
    >
      <div className="max-w-[1120px] mx-auto px-6 h-full flex items-center justify-between">
        <Link
          to="/"
          className="flex items-center gap-2.5 font-disp font-semibold text-[15px] tracking-tight transition-colors"
          style={{ color: dark ? '#fff' : 'var(--color-ink)' }}
        >
          <span className="w-2 h-2 rounded-full bg-brand pulse-dot" />
          跨境情报雷达
        </Link>
        <nav
          className="flex items-center gap-5 text-[13px] transition-colors"
          style={{ color: dark ? 'rgba(255,255,255,.72)' : 'var(--color-muted)' }}
        >
          <Link className="hover:opacity-100 opacity-90" to="/upgrade">
            定价
          </Link>
          {email ? (
            <>
              <span className="font-mono text-[12px] opacity-70">{email}</span>
              <Link className="hover:opacity-100 opacity-90" to="/">
                退出
              </Link>
            </>
          ) : (
            <Link className="hover:opacity-100 opacity-90" to="/login">
              登录
            </Link>
          )}
        </nav>
      </div>
    </header>
  )
}
